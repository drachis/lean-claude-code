import json
import re

from behave import given, then
from parts_steps import talk
from steps import ROOT, commit, put

DOCS = ["README.md", *sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "docs").glob("*.md"))]


def text(name): return (ROOT / name).read_text("utf-8")


def links(name):
    prose = re.sub(r"```.*?```", "", text(name), flags=re.S)
    return [x for x in re.findall(r"\]\(([^)\s]+)\)", prose) if "://" not in x]


def anchors(name): return {re.sub(r"[^\w\- ]", "", h.lower()).strip().replace(" ", "-") for h in re.findall(r"^#+ (.+)$", text(name), re.M)}


def leads_to(name, link):
    path, _, part = link.partition("#")
    return ((ROOT / name).parent / path).resolve() if path else ROOT / name, part


@then("every link between the documents and to files here leads to something")
def _(c):
    for name in DOCS:
        for link in links(name):
            f, part = leads_to(name, link)
            assert f.exists(), f"{name}: {link}"
            assert not part or part in anchors(f.relative_to(ROOT).as_posix()), f"{name}: {link}"


@then("the README leads to every document")
def _(c):
    seen, new = set(), {"README.md"}
    while new:
        name = new.pop()
        seen.add(name)
        found = {leads_to(name, x)[0] for x in links(name)}
        new |= {f.relative_to(ROOT).as_posix() for f in found if f.suffix == ".md"} - seen
    assert seen >= set(DOCS), set(DOCS) - seen


@given('the example files of "{name}" are in it')
def _(c, name):
    put(c, "data/timing.json", '{"fade": {"length": 0.25, "hold": 1.0}}\n')
    shown = "\n".join(re.findall(r"```toml\n(.*?)```", text(name), re.S))
    found = re.findall(r"^# (\.game/\S+).*\n((?:(?!# \.game/).*\n?)*)", shown, re.M)
    assert found
    for path, body in found:
        put(c, path, body.strip() + "\n")
    if not any("/things/timing" in path for path, _ in found):      # the README leaves this one out, and says where the rest is
        put(c, ".game/things/timing.toml", 'files = "data/timing.json"\neach = "value"\n')
    commit(c, "As the documents say")


@then("every option of lean.py, game.py and bot.py in the documents exists")
def _(c):
    shown = [(prog, flag) for name in DOCS for row in re.findall(r"(?:^|`)[^`\n]*?((?:lean|game|bot)\.py [^`\n]*)", text(name), re.M)
             for prog in [row.split(".")[0]] for flag in re.findall(r"(?<!\S)--[a-z-]+", row)]
    assert len(shown) > 5, shown
    for prog, flag in shown:
        assert f'"{flag}"' in text(f"{prog}.py"), f"{prog}.py {flag}"


@then("the install commands match the plugin and its marketplace")
def _(c):
    market, plugin = (json.loads(text(f".claude-plugin/{x}.json")) for x in ("marketplace", "plugin"))
    assert [p["name"] for p in market["plugins"]] == [plugin["name"]]
    for name in DOCS:
        for what in re.findall(r"claude plugin (?:install|update) (\S+?)[`\s]", text(name)):
            assert what == f"{plugin['name']}@{market['name']}", (name, what)
        for repo in re.findall(r"claude plugin marketplace add (\S+)", text(name)):
            assert plugin["repository"].endswith("/" + repo), (name, repo)


@then("every slash command in the documents is a skill of the plugin")
def _(c):
    named = {x for name in DOCS for x in re.findall(r"`/lean:(\w+)`", text(name))}
    assert named == {p.parent.name for p in (ROOT / "skills").glob("*/SKILL.md")}, named


@then('the server\'s tools are the ones "{name}" names')
def _(c, name):
    talk(c, {"method": "ping"})
    said = re.search(r"The tools are (.*?) and one for each action", text(name), re.S)[1]
    have = {t["name"] for t in talk(c, {"method": "tools/list"})["result"]["tools"]}
    assert set(re.findall(r"`(\w+)`", said)) | {"play_level"} == have, have


@then("every percentage and price in the README is also in the documents")
def _(c):
    there = "\n".join(text(n) for n in DOCS[1:])
    figures = re.findall(r"\d+%|\$\d+\.\d\d", text("README.md"))
    assert len(figures) > 4 and not [x for x in figures if x not in there], figures
