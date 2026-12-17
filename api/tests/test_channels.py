from app.services.channels import render
from app.services.customers import mask_phone


def test_bold_to_html():
    assert render("**Khamrah** 199 AZN", "telegram") == "<b>Khamrah</b> 199 AZN"


def test_html_is_escaped_before_bold():
    assert render("**A&B** <10%", "telegram") == "<b>A&amp;B</b> &lt;10%"


def test_web_keeps_markdown():
    assert render("**Khamrah**", "web") == "**Khamrah**"


def test_masked_phone_survives_render():
    mask = mask_phone("+994501234567")
    assert mask == "+994 50 ••• •• 67"
    assert render(f"Nömrə: {mask}", "telegram") == f"Nömrə: {mask}"