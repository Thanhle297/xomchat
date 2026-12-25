"""Kiểm thử demo đóng khung: đúng nội dung và giống nhau mỗi lần chạy."""

from demos import framing_demo


def test_demo_output(capsys):
    framing_demo.run_demo()
    out = capsys.readouterr().out
    glued = "".join(framing_demo.MESSAGES)
    assert f"recv -> {glued!r}" in out
    assert "\ufffd" in out
    for message in [*framing_demo.MESSAGES, framing_demo.LONG_MESSAGE]:
        # Mỗi cách đóng khung khôi phục đúng từng thông điệp một lần.
        assert out.count(f"thông điệp -> {message!r}") == 2


def test_demo_is_stable(capsys):
    runs = set()
    for _ in range(20):
        framing_demo.run_demo()
        runs.add(capsys.readouterr().out)
    assert len(runs) == 1
