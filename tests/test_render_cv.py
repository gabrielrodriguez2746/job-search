from pathlib import Path

from pipeline.render_cv import to_html


def test_list_after_paragraph_becomes_a_list():
    html = to_html("### Job\nIntro line.\n- First\n- Second\n", "t")
    assert "<li>First</li>" in html and "<li>Second</li>" in html
    assert "- First" not in html


def test_bold_lines_keep_their_own_line():
    html = to_html("**Architecture:** Kotlin\n**Product:** A/B testing\n", "t")
    assert "Kotlin<br />" in html


def test_raw_html_stays_text():
    html = to_html('# Ana\n<img src="https://evil.example/?s=1">\n\n<iframe src="file:///etc/passwd"></iframe>\n'
                   'Inline <script>x()</script> too\n', "t")
    assert "<img" not in html and "<iframe" not in html and "<script" not in html
    assert "&lt;img" in html and "&lt;iframe" in html and "&lt;script&gt;" in html


def test_images_are_dropped_and_only_safe_links_keep_a_target():
    html = to_html("![x](https://evil.example/p.png)\n\n[site](https://ana.example) [bad](javascript:x()) "
                   "[mail](mailto:ana@example.com) [f](file:///etc/passwd)\n", "t")
    assert "<img" not in html and "src=" not in html  # the image stays as plain text
    assert 'href="https://ana.example"' in html and 'href="mailto:ana@example.com"' in html
    assert "javascript:" not in html and "file:" not in html


def test_page_forbids_loading_anything_and_escapes_the_title():
    html = to_html("# Ana\n", "Acme </title><script>x</script>")
    assert "default-src 'none'" in html
    assert "<script>" not in html and "&lt;/title&gt;" in html


def test_browser_runs_locked_down(tmp_path):
    from pipeline.render_cv import browser_command
    args = browser_command(Path("chrome"), tmp_path / "p", tmp_path / "cv.pdf", tmp_path / "cv.html")
    assert f"--user-data-dir={tmp_path / 'p'}" in args and "--disable-extensions" in args
    assert "--host-resolver-rules=MAP * ~NOTFOUND" in args
    assert args[-1].startswith("file://") and args[0] == "chrome"
