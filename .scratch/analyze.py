import collections
import os
import re
import subprocess

root = ".scratch/repos"


def git(p, *a):
    return subprocess.run(
        ["git", "-c", "safe.directory=*", "-C", p] + list(a), capture_output=True
    ).stdout.decode("utf-8", "replace")


kw = [
    "redis", "jwt", "postgres", "kubernetes", "docker", "sqlite", "unittest",
    "http.server", "crc", "tombstone", "fsync", "wal", "fixed", "seed",
    "random", "timestep", "cache", "coverage", "latency",
]

for c in sorted(os.listdir(root)):
    for r in sorted(os.listdir(os.path.join(root, c))):
        p = os.path.join(root, c, r)
        files = [f for f in git(p, "ls-tree", "-r", "--name-only", "main").splitlines() if f]
        corpus = {}
        for f in files:
            if re.search(r"\.(js|ts|py|java|c|cpp|h|hpp|sql|json|md|sh|toml|css|html)$", f):
                corpus[f] = git(p, "cat-file", "blob", "main:" + f)
        tests = sum(
            len(re.findall(r"(?m)^\s*(?:def test_|public void test|it\(|test\()", t))
            for f, t in corpus.items() if "test" in f.lower()
        )
        testfiles = sum(1 for f in files if "test" in f.lower())
        authors = collections.Counter(git(p, "log", "--format=%an", "main").splitlines())
        total = sum(authors.values()) or 1
        hits = [k for k in kw if any(k in t.lower() for t in corpus.values())]
        loc = sum(len(t.splitlines()) for t in corpus.values())
        print(f"{c}/{r}: files={len(files)} loc={loc} testfiles={testfiles} testfns={tests}")
        print("   authors: " + ", ".join(f"{a}={n*100//total}%" for a, n in authors.most_common()))
        print(f"   keywords: {hits}")
