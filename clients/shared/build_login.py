"""把 clients/shared/login.html 生成 Python / Java 两边的登录页模块。"""
from __future__ import annotations

import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = (ROOT / "shared" / "login.html").read_text(encoding="utf-8")


def render_python() -> str:
    tpl_literal = json.dumps(TEMPLATE, ensure_ascii=False)
    return f'''"""登录页（由 clients/shared/build_login.py 生成，勿手改）。"""
from __future__ import annotations

import html

TEMPLATE = {tpl_literal}


def render(base: str, user: str, remember: bool, error: str = "", theme: str = "pink") -> str:
    if theme not in ("pink", "light", "dark"):
        theme = "pink"
    err_html = ""
    display = "none"
    if error:
        display = "block"
        err_html = (
            '<div class="err"><b>连不上面板</b>'
            + html.escape(error)
            + "</div>"
        )
    return (
        TEMPLATE.replace("{{{{BASE}}}}", html.escape(base))
        .replace("{{{{USER}}}}", html.escape(user))
        .replace("{{{{REMEMBER}}}}", "checked" if remember else "")
        .replace("{{{{ERR_DISPLAY}}}}", display)
        .replace("{{{{ERR_HTML}}}}", err_html)
        .replace("{{{{THEME}}}}", "pink")
    )
'''


def java_literal(text: str) -> str:
    out = []
    for i, line in enumerate(text.split("\n")):
        line = line.replace("\\", "\\\\").replace('"', '\\"')
        prefix = "            " if i == 0 else "            + "
        out.append(f'{prefix}"{line}\\n"')
    return "\n".join(out)


def render_java() -> str:
    return f'''package com.tidehouse.app;

/** 登录页（由 clients/shared/build_login.py 生成，勿手改）。 */
public final class LoginPage {{
    private LoginPage() {{}}

    private static final String TEMPLATE =
{java_literal(TEMPLATE)};

    public static String render(String base, String user, boolean remember, String error) {{
        String err = "";
        String display = "none";
        if (error != null && !error.isEmpty()) {{
            display = "block";
            err = "<div class=\\"err\\"><b>连不上面板</b>" + esc(error) + "</div>";
        }}
        return TEMPLATE
                .replace("{{{{BASE}}}}", esc(base == null ? "" : base))
                .replace("{{{{USER}}}}", esc(user == null ? "" : user))
                .replace("{{{{REMEMBER}}}}", remember ? "checked" : "")
                .replace("{{{{ERR_DISPLAY}}}}", display)
                .replace("{{{{ERR_HTML}}}}", err)
                .replace("{{{{THEME}}}}", "pink");
    }}

    private static String esc(String s) {{
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                .replace("\\"", "&quot;");
    }}
}}
'''


def main() -> None:
    (ROOT / "desktop" / "login_page.py").write_text(render_python(), encoding="utf-8")
    (ROOT / "android" / "java" / "com" / "tidehouse" / "app" / "LoginPage.java").write_text(
        render_java(), encoding="utf-8")
    print("login page generated")


if __name__ == "__main__":
    main()
