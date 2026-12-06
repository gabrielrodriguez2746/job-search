from pipeline.render_cv import to_html


def test_list_after_paragraph_becomes_a_list():
    html = to_html("### Job\nIntro line.\n- First\n- Second\n", "t")
    assert "<li>First</li>" in html and "<li>Second</li>" in html
    assert "- First" not in html


def test_bold_lines_keep_their_own_line():
    html = to_html("**Architecture:** Kotlin\n**Product:** A/B testing\n", "t")
    assert "Kotlin<br />" in html
