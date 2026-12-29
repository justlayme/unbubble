#!/usr/bin/env python3
"""Unbubble Notes Export 3: reads Notes in small pages the app asks for.

Export 2 asked Notes for every note at once. iOS 27 ends the Notes app when any one value of
a note (its photos and files, above all) is over 10 MB ("LNValue payload exceeds the
10485760-byte per-value cap"), so one heavy note ended the run before a single note arrived.
No filter leaves such a note out, so the app asks for a few notes at a time by the day they
were made and, when a page ends the run, works around the note that did it.

Input: the token. Everything goes to the Unbubble app on this iPhone, http://127.0.0.1:47822.
  POST /shortcut/notes/v3/next  {version}  ->  {stop, from, to, order, limit}
       stop 1 ends the run; order "new" is latest first, "old" oldest first
  Find Notes made after `from` and before `to`, at most `limit`
  POST /shortcut/notes/v3/note  {title, body, text, folder, created, modified}  once per note -> {stop}
  POST /shortcut/notes/v3/page  {count}    the page is whole

Usage: build-notes-export-3.py <out.shortcut>   (unsigned)
  shortcuts sign --mode anyone --input <out.shortcut> --output "Unbubble Notes Export 3.shortcut"
NOTES_BUNDLE=com.apple.Notes builds a copy that runs on a Mac, for tests; NOTES_PORT sends it to a stub.
"""
import os
import plistlib
import sys
import uuid

LOCAL = f"http://127.0.0.1:{os.environ.get('NOTES_PORT', '47822')}/shortcut/notes/v3"
OBJ = "\ufffc"
IS = 4
AFTER, BEFORE = 2, 0
PAGES = 5000
# Notes properties go by the names Shortcuts shows. By their ids ("creationDate") Shortcuts drops
# them without a word: no filter, no sort and empty texts (2026-12-01, 2026-12-13).
NAME, CONTENT, FOLDER, CREATED, MODIFIED = "Name", "Content", "Folder", "Creation Date", "Modification Date"
# iOS 27.3 calls the text "Body". Whichever of the two the phone doesn't know comes empty.
BODY = "Body"
NOTES_BUNDLE = os.environ.get("NOTES_BUNDLE", "com.apple.mobilenotes")


def U():
    return str(uuid.uuid4()).upper()


def action(ident, params):
    return {"WFWorkflowActionIdentifier": ident, "WFWorkflowActionParameters": {"UUID": U(), **params}}


def text(s):
    return {"Value": {"string": s}, "WFSerializationType": "WFTextTokenString"}


def ref_text(ref, before=""):
    return {"Value": {"string": before + OBJ, "attachmentsByRange": {f"{{{len(before)}, 1}}": ref}}, "WFSerializationType": "WFTextTokenString"}


def attach(ref):
    return {"Value": ref, "WFSerializationType": "WFTextTokenAttachment"}


def var(name, *props):
    ref = {"VariableName": name, "Type": "Variable"}
    if props:
        ref["Aggrandizements"] = [{"Type": "WFPropertyVariableAggrandizement", "PropertyName": p} for p in props]
    return ref


def out(a, name):
    return {"OutputUUID": a["WFWorkflowActionParameters"]["UUID"], "Type": "ActionOutput", "OutputName": name}


def setvar(a, name, variable):
    return action("is.workflow.actions.setvariable", {"WFInput": attach(out(a, name)), "WFVariableName": variable})


def when(variable, value, then, otherwise=None):
    """If <variable> is <value>, compared as text."""
    g = U()
    cond = lambda mode, **extra: action("is.workflow.actions.conditional", {"GroupingIdentifier": g, "WFControlFlowMode": mode, **extra})
    head = cond(0, WFCondition=IS, WFInput={"Type": "Variable", "Variable": attach(var(variable))}, WFConditionalActionString=text(value))
    return [head] + then + ([cond(1)] + otherwise if otherwise is not None else []) + [cond(2)]


def post(path, items):
    fields = lambda pairs: {"Value": {"WFDictionaryFieldValueItems": [{"WFItemType": 0, "WFKey": text(k), "WFValue": v} for k, v in pairs]},
                            "WFSerializationType": "WFDictionaryFieldValue"}
    return action("is.workflow.actions.downloadurl", {
        "WFURL": text(LOCAL + path), "WFHTTPMethod": "POST", "WFHTTPBodyType": "JSON", "ShowHeaders": False,
        "WFHTTPHeaders": fields([("X-Unbubble-Token", ref_text(var("Token")))]), "WFJSONValues": fields(items)})


def value_of(reply, key, variable, tag=""):
    """A reply's value as text. "x" + value, never has-value: an empty text has a value."""
    got = action("is.workflow.actions.getvalueforkey", {"WFInput": attach(out(reply, "Contents of URL")), "WFGetDictionaryValueType": "Value", "WFDictionaryKey": key})
    held = action("is.workflow.actions.gettext", {"WFTextActionText": ref_text(out(got, "Dictionary Value"), before=tag)})
    return [got, held, setvar(held, "Text", variable)]


def stop_if_told(reply):
    return value_of(reply, "stop", "StopTag", tag="x") + when("StopTag", "x1", [action("is.workflow.actions.exit", {})])


def as_date(variable, name):
    d = action("is.workflow.actions.detect.date", {"WFInput": attach(var(variable))})
    return [d, setvar(d, "Dates", name)]


def find(order):
    row = lambda operator, name: {"Operator": operator, "Property": CREATED, "Removable": True, "Values": {"Date": attach(var(name))}}
    limit = action("is.workflow.actions.number", {"WFNumberActionNumber": attach(var("Limit"))})
    f = action(NOTES_BUNDLE + ".NoteEntity", {
        "AppIntentDescriptor": {"ActionRequiresAppInstallation": True, "BundleIdentifier": NOTES_BUNDLE,
                                "AppIntentIdentifier": "NoteEntity", "Name": "Notes", "TeamIdentifier": "0000000000"},
        "WFContentItemFilter": {"Value": {"WFActionParameterFilterPrefix": 1, "WFContentPredicateBoundedDate": False,
                                          "WFActionParameterFilterTemplates": [row(AFTER, "From"), row(BEFORE, "To")]},
                                "WFSerializationType": "WFContentPredicateTableTemplate"},
        "WFContentItemSortProperty": CREATED, "WFContentItemSortOrder": order,
        "WFContentItemLimitEnabled": True, "WFContentItemLimitNumber": attach(out(limit, "Number"))})
    return [limit, f, setvar(f, "Notes", "Found")]


def build():
    token = action("is.workflow.actions.gettext", {"WFTextActionText": ref_text({"Type": "ExtensionInput"})})
    ask = post("/next", [("version", text("3"))])
    pages, notes = U(), U()
    A = [token, setvar(token, "Text", "Token"),
         action("is.workflow.actions.repeat.count", {"GroupingIdentifier": pages, "WFControlFlowMode": 0, "WFRepeatCount": PAGES}), ask]
    A += stop_if_told(ask)
    for key, variable in (("from", "FromText"), ("to", "ToText"), ("limit", "Limit"), ("order", "Order")):
        A += value_of(ask, key, variable)
    A += as_date("FromText", "From") + as_date("ToText", "To")
    # Which end the pages start from is fixed in a Find, so there are two.
    A += when("Order", "old", find("Oldest First"), find("Latest First"))
    count = action("is.workflow.actions.count", {"Input": attach(var("Found")), "WFCountType": "Items"})
    A += [count, setvar(count, "Count", "PageCount"),
          action("is.workflow.actions.repeat.each", {"GroupingIdentifier": notes, "WFControlFlowMode": 0, "WFInput": attach(var("Found"))})]
    dates = [action("is.workflow.actions.format.date", {"WFDateFormatStyle": "ISO 8601", "WFISO8601IncludeTime": True, "WFDate": ref_text(var("Repeat Item 2", p))})
             for p in (CREATED, MODIFIED)]
    sent = post("/note", [("title", ref_text(var("Repeat Item 2", NAME))), ("body", ref_text(var("Repeat Item 2", CONTENT))), ("text", ref_text(var("Repeat Item 2", BODY))),
                          ("folder", ref_text(var("Repeat Item 2", FOLDER))),
                          ("created", ref_text(out(dates[0], "Formatted Date"))), ("modified", ref_text(out(dates[1], "Formatted Date")))])
    A += dates + [sent] + stop_if_told(sent)
    A += [action("is.workflow.actions.repeat.each", {"GroupingIdentifier": notes, "WFControlFlowMode": 2}),
          post("/page", [("count", ref_text(var("PageCount")))]),
          action("is.workflow.actions.repeat.count", {"GroupingIdentifier": pages, "WFControlFlowMode": 2})]
    return {
        "WFWorkflowMinimumClientVersionString": "1113", "WFWorkflowMinimumClientVersion": 1113, "WFWorkflowClientVersion": "5037.0.19",
        "WFWorkflowIcon": {"WFWorkflowIconStartColor": 4292093695, "WFWorkflowIconGlyphNumber": 59446},
        "WFWorkflowOutputContentItemClasses": [], "WFWorkflowInputContentItemClasses": ["WFStringContentItem"],
        "WFWorkflowNoInputBehavior": {"Name": "WFWorkflowNoInputBehaviorShowError", "Parameters": {"Error": "Open Unbubble and tap Start notes export."}},
        "WFWorkflowHasOutputFallback": False, "WFWorkflowTypes": [], "WFWorkflowImportQuestions": [], "WFQuickActionSurfaces": [],
        "WFWorkflowHasShortcutInputVariables": True, "WFWorkflowActions": A,
    }


def check(sc):
    open_groups, known = [], set()
    for a in sc["WFWorkflowActions"]:
        p = a["WFWorkflowActionParameters"]
        mode = p.get("WFControlFlowMode")
        if mode == 0: open_groups.append(p["GroupingIdentifier"])
        if mode in (1, 2): assert open_groups[-1] == p["GroupingIdentifier"], "groups cross"
        if mode == 2: open_groups.pop()
        known.add(p["UUID"])
        def walk(v):
            if isinstance(v, dict):
                if v.get("Type") == "ActionOutput": assert v["OutputUUID"] in known, "an output is used before it is made"
                for x in v.values(): walk(x)
            elif isinstance(v, list):
                for x in v: walk(x)
        walk(p)
    assert not open_groups
    flat = plistlib.dumps(sc).decode()
    for raw in ("creationDate", "modificationDate", "<string>name</string>", "<string>content</string>", "<string>folder</string>"):
        used = [k for k in ("PropertyName", "Property", "WFContentItemSortProperty") if f"<key>{k}</key>" in flat and __import__("re").search(rf"<key>{k}</key>\s*" + (raw if raw[0] == "<" else f"<string>{raw}</string>"), flat)]
        assert not used, f"{raw} is an id, not a name Shortcuts knows"
    assert "https://" not in plistlib.dumps(sc).decode(), "nothing goes to the web"


if __name__ == "__main__":
    if len(sys.argv) != 2: sys.exit(__doc__)
    sc = build(); check(sc)
    with open(sys.argv[1], "wb") as f: plistlib.dump(sc, f, fmt=plistlib.FMT_BINARY)
    print(f"wrote {sys.argv[1]} (unsigned, {len(sc['WFWorkflowActions'])} actions)")
