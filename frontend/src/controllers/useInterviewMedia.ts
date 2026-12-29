import { useCallback, useEffect, useRef, useState } from "react"
import type { SttRequest, SttResponse } from "../types/api"

export interface MediaSubmitExtra {
  readonly snapshot_base64?: string
  readonly speech_text?: string
  readonly audio?: Record<string, number>
}

interface MediaOptions {
  readonly sttConfigured: boolean
  readonly onEvent: (type: string, extra?: Record<string, unknown>) => void
  readonly onSpeech: (text: string) => void
  readonly transcribe: (payload: SttRequest) => Promise<SttResponse>
}

function blobToBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      const result = typeof reader.result === "string" ? reader.result : ""
      const comma = result.indexOf(",")
      resolve(comma >= 0 ? result.slice(comma + 1) : result)
    }
    reader.onerror = () => reject(new Error("Could not read the audio recording."))
    reader.readAsDataURL(blob)
  })
}

/**
 * Optional local media capture for the viewee: camera snapshots, microphone
 * level, screen share flags and speech-to-text. Everything stays on this
 * machine and every control is opt-in.
 */
export function useInterviewMedia(options: MediaOptions) {
  const { sttConfigured, onEvent, onSpeech, transcribe } = options
  const [cameraOn, setCameraOn] = useState(false)
  const [screenOn, setScreenOn] = useState(false)
  const [recording, setRecording] = useState(false)
  const [transcribing, setTranscribing] = useState(false)
  const [mediaError, setMediaError] = useState<string | null>(null)
  const [speechText, setSpeechText] = useState("")
  const [audioSummary, setAudioSummary] = useState<string>("")
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const cameraStreamRef = useRef<MediaStream | null>(null)
  const screenStreamRef = useRef<MediaStream | null>(null)
  const recorderRef = useRef<MediaRecorder | null>(null)
  const speechStreamRef = useRef<MediaStream | null>(null)
  const audioContextRef = useRef<AudioContext | null>(null)
  const audioTimerRef = useRef<number | null>(null)
  const audioSamplesRef = useRef<{ rms: number[]; startedAt: number }>({ rms: [], startedAt: 0 })
  const audioStatsRef = useRef<Record<string, number> | undefined>(undefined)
  const speechTextRef = useRef("")

  const stopCamera = useCallback(() => {
    cameraStreamRef.current?.getTracks().forEach((track) => track.stop())
    cameraStreamRef.current = null
    if (videoRef.current) videoRef.current.srcObject = null
    setCameraOn(false)
  }, [])

  const toggleCamera = useCallback(async () => {
    setMediaError(null)
    if (cameraStreamRef.current) {
      stopCamera()
      onEvent("camera_off")
      return
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      setMediaError("This browser does not offer a camera.")
      return
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false })
      cameraStreamRef.current = stream
      if (videoRef.current) {
        videoRef.current.srcObject = stream
        void videoRef.current.play().catch(() => undefined)
      }
      setCameraOn(true)
      onEvent("camera_on")
    } catch {
      setMediaError("The camera could not start. Check the browser permission.")
    }
  }, [onEvent, stopCamera])

  const stopScreen = useCallback(() => {
    screenStreamRef.current?.getTracks().forEach((track) => track.stop())
    screenStreamRef.current = null
    setScreenOn(false)
  }, [])

  const toggleScreen = useCallback(async () => {
    setMediaError(null)
    if (screenStreamRef.current) {
      stopScreen()
      onEvent("screen_share_stop")
      return
    }
    const getDisplay = navigator.mediaDevices?.getDisplayMedia?.bind(navigator.mediaDevices)
    if (!getDisplay) {
      setMediaError("This browser does not offer screen sharing.")
      return
    }
    try {
      const stream = await getDisplay({ video: true })
      screenStreamRef.current = stream
      const track = stream.getVideoTracks()[0]
      if (track) {
        track.addEventListener("ended", () => {
          screenStreamRef.current = null
          setScreenOn(false)
          onEvent("screen_share_stop")
        })
      }
      setScreenOn(true)
      onEvent("screen_share_start")
    } catch {
      setMediaError("Screen sharing was cancelled or is not allowed.")
    }
  }, [onEvent, stopScreen])

  const finishSpeech = useCallback(
    async (blob: Blob, mime: string) => {
      setRecording(false)
      onEvent("speech_stop")
      const samples = audioSamplesRef.current.rms
      const seconds = Math.max(0, (Date.now() - audioSamplesRef.current.startedAt) / 1000)
      if (samples.length > 0) {
        const avg = samples.reduce((sum, value) => sum + value, 0) / samples.length
        const peak = Math.max(...samples)
        const silent = samples.filter((value) => value < 0.01).length
        const stats = {
          avg_rms: Math.round(avg * 10000) / 10000,
          peak: Math.round(peak * 10000) / 10000,
          silence_ratio: Math.round((silent / samples.length) * 1000) / 1000,
          seconds: Math.round(seconds * 10) / 10,
        }
        audioStatsRef.current = stats
        setAudioSummary(`Mic average ${stats.avg_rms}, peak ${stats.peak}, silent ${Math.round(stats.silence_ratio * 100)}% of ${stats.seconds.toFixed(0)} s`)
      }
      if (!sttConfigured) {
        setMediaError("The voice recording is saved as mic level only. Local speech-to-text is not set up.")
        return
      }
      setTranscribing(true)
      try {
        const audio_base64 = await blobToBase64(blob)
        const reply = await transcribe({ audio_base64, mime })
        if (reply.available && reply.text) {
          speechTextRef.current = reply.text
          setSpeechText(reply.text)
          onSpeech(reply.text)
        } else {
          setMediaError(reply.error || "The local speech-to-text command returned no text.")
        }
      } catch (error) {
        setMediaError(error instanceof Error ? error.message : "Speech-to-text failed.")
      } finally {
        setTranscribing(false)
      }
    },
    [onEvent, onSpeech, sttConfigured, transcribe],
  )

  const stopSpeech = useCallback(() => {
    const recorder = recorderRef.current
    if (!recorder) return
    if (recorder.state !== "inactive") recorder.stop()
  }, [])

  const startSpeech = useCallback(async () => {
    setMediaError(null)
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setMediaError("This browser cannot record audio.")
      return
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      speechStreamRef.current = stream
      audioSamplesRef.current = { rms: [], startedAt: Date.now() }
      audioStatsRef.current = undefined
      const AudioCtor = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
      if (AudioCtor) {
        const context = new AudioCtor()
        audioContextRef.current = context
        const source = context.createMediaStreamSource(stream)
        const analyser = context.createAnalyser()
        analyser.fftSize = 1024
        source.connect(analyser)
        const buffer = new Float32Array(analyser.fftSize)
        audioTimerRef.current = window.setInterval(() => {
          analyser.getFloatTimeDomainData(buffer)
          let sum = 0
          for (let i = 0; i < buffer.length; i += 1) sum += buffer[i] * buffer[i]
          audioSamplesRef.current.rms.push(Math.sqrt(sum / buffer.length))
        }, 120)
      }
      const chunks: BlobPart[] = []
      const recorder = new MediaRecorder(stream)
      recorder.ondataavailable = (event) => {
        if (event.data && event.data.size > 0) chunks.push(event.data)
      }
      recorder.onstop = () => {
        if (audioTimerRef.current !== null) {
          window.clearInterval(audioTimerRef.current)
          audioTimerRef.current = null
        }
        audioContextRef.current?.close().catch(() => undefined)
        audioContextRef.current = null
        speechStreamRef.current?.getTracks().forEach((track) => track.stop())
        speechStreamRef.current = null
        const type = recorder.mimeType || "audio/webm"
        void finishSpeech(new Blob(chunks, { type }), type.split(";")[0])
      }
      recorderRef.current = recorder
      recorder.start()
      setRecording(true)
      onEvent("speech_start")
    } catch {
      setMediaError("The microphone could not start. Check the browser permission.")
    }
  }, [finishSpeech, onEvent])

  const snapshotBase64 = useCallback((): string | undefined => {
    const video = videoRef.current
    if (!cameraStreamRef.current || !video || !video.videoWidth) return undefined
    const scale = Math.min(1, 480 / video.videoWidth)
    const canvas = document.createElement("canvas")
    canvas.width = Math.max(1, Math.round(video.videoWidth * scale))
    canvas.height = Math.max(1, Math.round(video.videoHeight * scale))
    const context = canvas.getContext("2d")
    if (!context) return undefined
    context.drawImage(video, 0, 0, canvas.width, canvas.height)
    const dataUrl = canvas.toDataURL("image/jpeg", 0.6)
    const comma = dataUrl.indexOf(",")
    return comma >= 0 ? dataUrl.slice(comma + 1) : undefined
  }, [])

  const buildSubmitExtra = useCallback((): MediaSubmitExtra => {
    const extra: {
      snapshot_base64?: string
      speech_text?: string
      audio?: Record<string, number>
    } = {}
    const snapshot = snapshotBase64()
    if (snapshot) extra.snapshot_base64 = snapshot
    if (speechTextRef.current) {
      extra.speech_text = speechTextRef.current
      speechTextRef.current = ""
    }
    if (audioStatsRef.current) extra.audio = audioStatsRef.current
    return extra
  }, [snapshotBase64])

  const resetTurn = useCallback(() => {
    audioStatsRef.current = undefined
    speechTextRef.current = ""
    setSpeechText("")
    setAudioSummary("")
  }, [])

  useEffect(() => {
    return () => {
      if (audioTimerRef.current !== null) window.clearInterval(audioTimerRef.current)
      audioContextRef.current?.close().catch(() => undefined)
      cameraStreamRef.current?.getTracks().forEach((track) => track.stop())
      screenStreamRef.current?.getTracks().forEach((track) => track.stop())
      speechStreamRef.current?.getTracks().forEach((track) => track.stop())
    }
  }, [])

  return {
    videoRef,
    cameraOn,
    screenOn,
    recording,
    transcribing,
    mediaError,
    speechText,
    audioSummary,
    toggleCamera,
    toggleScreen,
    startSpeech,
    stopSpeech,
    buildSubmitExtra,
    resetTurn,
    clearError: () => setMediaError(null),
  }
}
