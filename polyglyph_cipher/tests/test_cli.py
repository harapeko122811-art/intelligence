"""CLI end-to-end (two users on one machine), incl. secret-leak check of all output."""

import os
import subprocess
import sys

import pytest

from conftest import ROOT

PASS_A = "alice-秘密-PASS-1111"
PASS_B = "bob-秘密-PASS-2222"
PSK = "共有-合言葉-3333"
VPASS = "vault-秘密-4444"


@pytest.fixture
def run(tmp_path):
    env = dict(os.environ, PA=PASS_A, PB=PASS_B, PSK=PSK, VP=VPASS, NEWVP="new-" + VPASS,
               PYTHONPATH=str(ROOT))
    transcript = []

    def _run(*args, stdin=None, ok=True):
        p = subprocess.run([sys.executable, "-m", "polyglyph", "-v", *args], input=stdin,
                           capture_output=True, text=True, env=env, cwd=tmp_path)
        transcript.append(p.stdout + p.stderr)
        if ok:
            assert p.returncode == 0, p.stderr
        return p

    _run.transcript = transcript
    _run.tmp = tmp_path
    _run.env = env
    return _run


def _fp(out: str) -> str:
    return [l for l in out.splitlines() if "フィンガープリント" in l][0].split(": ")[1]


def test_cli_full_flow(run):
    t = run.tmp
    A, B = ["--home", str(t / "a")], ["--home", str(t / "b")]
    fa = _fp(run(*A, "id", "init", "--name", "Alice", "--pass-env", "PA", "--kdf", "test").stdout)
    fb = _fp(run(*B, "id", "init", "--name", "Bob", "--pass-env", "PB", "--kdf", "test").stdout)
    # wrong fingerprint is refused
    p = run(*A, "contact", "add", "bob", "--card-file", str(t / "b/identity.pub"),
            "--fingerprint", fa, "--pass-env", "PA", ok=False)
    assert p.returncode == 1 and "一致しません" in p.stderr
    run(*A, "contact", "add", "bob", "--card-file", str(t / "b/identity.pub"), "--fingerprint", fb,
        "--pass-env", "PA")
    run(*B, "contact", "add", "alice", "--card-file", str(t / "a/identity.pub"), "--fingerprint", fa,
        "--pass-env", "PB")

    msg = "明日10時、渋谷で。\n合言葉は「山」🏔"
    (t / "msg.txt").write_text(msg, "utf-8")
    run(*A, "encrypt", "--to", "bob", "--in", "msg.txt", "--out", "msg.pg", "--wrap", "30", "--pass-env", "PA")
    out = run(*B, "decrypt", "--in", "msg.pg", "--pass-env", "PB")
    assert out.stdout.rstrip("\n") == msg and "alice" in out.stderr
    # Alice cannot decrypt a message addressed to Bob
    assert run(*A, "decrypt", "--in", "msg.pg", "--pass-env", "PA", ok=False).returncode == 1
    # tamper -> error, no plaintext
    pg = (t / "msg.pg").read_text("utf-8")
    (t / "bad.pg").write_text(pg[:-2] + ("2" if pg[-2] != "2" else "3") + pg[-1], "utf-8")
    bad = run(*B, "decrypt", "--in", "bad.pg", "--pass-env", "PB", ok=False)
    assert bad.returncode == 1 and "渋谷" not in bad.stdout

    # PSK mode via stdin
    ct = run("encrypt", "--psk", "--text", "パスフレーズ方式", "--pass-env", "PSK", "--kdf", "test").stdout
    assert run("decrypt", "--pass-env", "PSK", stdin=ct).stdout.strip() == "パスフレーズ方式"
    assert "psk" in run("inspect", stdin=ct).stdout

    # vault
    V = [*A, "vault", "--vault", str(t / "vault")]
    init = run(*V, "init", "--pass-env", "VP", "--kdf", "test").stdout
    code = [l.strip() for l in init.splitlines() if l.strip().count("-") == 11][0]
    run.env["RC"] = code
    rid = run(*V, "add", "--title", "設計メモ", "--tag", "設計", "--category", "設計書",
              "--text", "鍵は記録ごとに独立", "--pass-env", "VP").stdout.split()[1]
    assert "設計メモ" in run(*V, "search", "独立", "--fulltext", "--pass-env", "VP").stdout
    assert "鍵は記録ごとに独立" in run(*V, "show", rid[:8], "--pass-env", "VP").stdout
    assert "OK" in run(*V, "verify", "--pass-env", "VP").stdout
    run(*V, "backup", str(t / "v.bak"), "--pass-env", "VP")
    run(*V, "recover", "--recovery-env", "RC", "--new-pass-env", "NEWVP", "--kdf", "test")
    assert "設計メモ" in run(*V, "list", "--pass-env", "NEWVP").stdout
    R = [*A, "vault", "--vault", str(t / "restored")]
    run(*R, "restore", str(t / "v.bak"), "--pass-env", "VP")
    exp = run(*R, "export", rid[:8], "--pass-env", "VP")
    assert "鍵は記録ごとに独立" in exp.stdout and "警告" in exp.stderr

    # 9. no secret appears in any output of any command (verbose logging on)
    everything = "\n".join(run.transcript)
    for secret in [PASS_A, PASS_B, PSK, VPASS, "new-" + VPASS]:
        assert secret not in everything
