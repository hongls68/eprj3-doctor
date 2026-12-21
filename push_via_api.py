# -*- coding: utf-8 -*-
"""git 协议被墙时，用 GitHub REST API（Git Data API）推送本地新 commit。

逐 commit 重放：blobs -> trees(base_tree 链) -> commits -> 最后更新 ref。
凭据从 git credential manager 读取，不落盘、不回显。
用法: python push_via_api.py <起始commit(不含)> [最新commit]
"""
import base64
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

REPO = "hongls68/eprj3-doctor"
API = "https://api.github.com/repos/" + REPO


def get_token():
    p = subprocess.run(
        ["git", "credential", "fill"],
        input=b"protocol=https\nhost=github.com\n\n",
        capture_output=True, timeout=60,
    )
    for line in p.stdout.decode().splitlines():
        if line.startswith("password="):
            return line[len("password="):]
    raise SystemExit("未找到 github.com 凭据")


def api(method, path, token, body=None, retries=3):
    url = API + path if path.startswith("/") else path
    data = json.dumps(body).encode() if body is not None else None
    for attempt in range(retries):
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Authorization", "Bearer " + token)
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("User-Agent", "eprj3-doctor-pusher")
        if data:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            detail = e.read().decode()[:200]
            if e.code in (500, 502, 503) and attempt < retries - 1:
                time.sleep(3 * (attempt + 1))
                continue
            raise SystemExit("API %s %s -> %d: %s" % (method, path, e.code, detail))
        except OSError as e:
            if attempt < retries - 1:
                time.sleep(3 * (attempt + 1))
                continue
            raise SystemExit("网络错误 %s %s: %s" % (method, path, e))
    raise SystemExit("重试耗尽")


def git(*args, binary=False):
    p = subprocess.run(["git"] + list(args), capture_output=True)
    if p.returncode != 0:
        raise SystemExit("git %s 失败: %s" % (args, p.stderr.decode(errors="replace")[:300]))
    return p.stdout if binary else p.stdout.decode("utf-8", errors="replace")


def is_binary(data):
    return b"\0" in data[:8000]


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    start = sys.argv[1]           # 不含，从它的子 commit 开始推
    tip = sys.argv[2] if len(sys.argv) > 2 else "main"
    token = get_token()

    remote = api("GET", "/git/ref/heads/main", token)
    parent_sha = remote["object"]["sha"]
    parent_tree = api("GET", "/git/commits/" + parent_sha, token)["tree"]["sha"]
    print("远端 main =", parent_sha[:10])

    # 本地待推 commit 列表（旧->新）
    out = git("rev-list", "--reverse", start + ".." + tip).split()
    print("待推 commit 数:", len(out))

    for sha in out:
        files = git("diff", "--name-only", "-z", sha + "^", sha).split("\0")
        files = [f for f in files if f]
        tree_entries = []
        for f in files:
            mode = git("ls-tree", sha, "--", f).split()[0] if files else "100644"
            content = git("cat-file", "blob", "%s:%s" % (sha, f), binary=True)
            blob = api("POST", "/git/blobs", token, {
                "content": base64.b64encode(content).decode(),
                "encoding": "base64",
            })
            tree_entries.append({"path": f, "mode": mode, "type": "blob", "sha": blob["sha"]})
            print("  blob %8d  %s" % (len(content), f))
        # 上一 commit 在远端重建后的 tree 作为 base_tree
        base_tree = parent_tree
        tree = api("POST", "/git/trees", token,
                   {"base_tree": base_tree, "tree": tree_entries})
        parent_tree = tree["sha"]
        msg = git("log", "-1", "--format=%B", sha).strip()
        commit = api("POST", "/git/commits", token, {
            "message": msg, "tree": parent_tree, "parents": [parent_sha],
        })
        parent_sha = commit["sha"]
        print("commit %s -> %s (%d files)" % (sha[:8], parent_sha[:10], len(files)))

    force = "--force" in sys.argv
    api("PATCH", "/git/refs/heads/main", token, {"sha": parent_sha, "force": force})
    print("ref 已更新 ->", parent_sha[:10], "(force)" if force else "")
    print("完成: https://github.com/%s" % REPO)


if __name__ == "__main__":
    main()