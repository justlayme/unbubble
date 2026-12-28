#!/usr/bin/env python3
"""Unbubble Notes Export 4: sends Apple Notes to unbubble.my/notes and to Lect, in small pages.

It takes the place of Unbubble Notes Export 1, which asked Notes for every note at once. iOS ends
the Notes app when any one value of a note (its photos and files, above all) is over 10 MB, so
one heavy note ended the run before a single note arrived. This one is Unbubble Notes Export 3
(ios/Shortcut) with another address: the server says which few notes to ask for next and, when a
page ends the run, works around the note that did it (unbubble-api app/notes_plan.py).

Input: the one-import token the web page's link carries.
  POST /shortcut/notes/v4/next  {version}  ->  {stop, from, to, order, limit}
       stop 1 ends the run; order "new" is latest first, "old" oldest first
  Find Notes made after `from` and before `to`, at most `limit`
  POST /shortcut/notes/v4/page  {count, notes}  ->  {stop}
       notes: one JSON object a line, {title, body, text, folder, created, modified}. All in one
       request, since Shortcuts asks about an action that sends a note at a time over and over.

Usage: build-notes-export-4.py <out.shortcut>   (unsigned)
  shortcuts sign --mode anyone --input <out.shortcut> --output "Unbubble Notes Export 4.shortcut"
NOTES_API sends a test copy to another server; NOTES_BUNDLE=com.apple.Notes builds one that runs on a Mac.
"""
import os
import plistlib
import sys
import uuid

API = os.environ.get("NOTES_API", "https://api.unbubble.my")
V4 = API + "/shortcut/notes/v4"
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


def fields(pairs):
    return {"Value": {"WFDictionaryFieldValueItems": [{"WFItemType": 0, "WFKey": text(k), "WFValue": v} for k, v in pairs]},
            "WFSerializationType": "WFDictionaryFieldValue"}


def post(path, items):
    return action("is.workflow.actions.downloadurl", {
        "WFURL": text(V4 + path), "WFHTTPMethod": "POST", "WFHTTPBodyType": "JSON", "ShowHeaders": False,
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
    ask = post("/next", [("version", text("4"))])
    pages, notes = U(), U()
    A = [token, setvar(token, "Text", "Token"),
         action("is.workflow.actions.repeat.count", {"GroupingIdentifier": pages, "WFControlFlowMode": 0, "WFRepeatCount": PAGES}), ask]
    # Without a page to read (told to stop, or a reply that isn't the server's) there is nothing to go on with.
    A += value_of(ask, "stop", "StopTag", tag="x") + when("StopTag", "x0", [], [action("is.workflow.actions.exit", {})])
    for key, variable in (("from", "FromText"), ("to", "ToText"), ("limit", "Limit"), ("order", "Order")):
        A += value_of(ask, key, variable)
    A += as_date("FromText", "From") + as_date("ToText", "To")
    # Which end the pages start from is fixed in a Find, so there are two.
    A += when("Order", "old", find("Oldest First"), find("Latest First"))
    count = action("is.workflow.actions.count", {"Input": attach(var("Found")), "WFCountType": "Items"})
    empty = action("is.workflow.actions.gettext", {"WFTextActionText": text("")})
    A += [count, setvar(count, "Count", "PageCount"), empty, setvar(empty, "Text", "Lines"),
          action("is.workflow.actions.repeat.each", {"GroupingIdentifier": notes, "WFControlFlowMode": 0, "WFInput": attach(var("Found"))})]
    dates = [action("is.workflow.actions.format.date", {"WFDateFormatStyle": "ISO 8601", "WFISO8601IncludeTime": True, "WFDate": ref_text(var("Repeat Item 2", p))})
             for p in (CREATED, MODIFIED)]
    # A dictionary as text is JSON on one line, whatever the note holds.
    note = action("is.workflow.actions.dictionary", {"WFItems": fields([
        ("title", ref_text(var("Repeat Item 2", NAME))), ("body", ref_text(var("Repeat Item 2", CONTENT))), ("text", ref_text(var("Repeat Item 2", BODY))),
        ("folder", ref_text(var("Repeat Item 2", FOLDER))),
        ("created", ref_text(out(dates[0], "Formatted Date"))), ("modified", ref_text(out(dates[1], "Formatted Date")))])})
    line = action("is.workflow.actions.gettext", {"WFTextActionText": ref_text(out(note, "Dictionary"))})
    A += dates + [note, line, action("is.workflow.actions.appendvariable", {"WFInput": attach(out(line, "Text")), "WFVariableName": "Lines"}),
                  action("is.workflow.actions.repeat.each", {"GroupingIdentifier": notes, "WFControlFlowMode": 2})]
    page = action("is.workflow.actions.text.combine", {"text": attach(var("Lines")), "WFTextSeparator": "New Lines"})
    sent = post("/page", [("count", ref_text(var("PageCount"))), ("notes", ref_text(out(page, "Combined Text")))])
    A += [page, sent] + stop_if_told(sent) + [action("is.workflow.actions.repeat.count", {"GroupingIdentifier": pages, "WFControlFlowMode": 2})]
    return {
        "WFWorkflowMinimumClientVersionString": "1113", "WFWorkflowMinimumClientVersion": 1113, "WFWorkflowClientVersion": "5037.0.19",
        "WFWorkflowIcon": {"WFWorkflowIconStartColor": 4292093695, "WFWorkflowIconGlyphNumber": 59446},
        "WFWorkflowOutputContentItemClasses": [], "WFWorkflowInputContentItemClasses": ["WFStringContentItem"],
        "WFWorkflowNoInputBehavior": {"Name": "WFWorkflowNoInputBehaviorShowError", "Parameters": {"Error": "Open unbubble.my/notes/app and tap Export my notes to start."}},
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
    urls = [a["WFWorkflowActionParameters"]["WFURL"]["Value"]["string"] for a in sc["WFWorkflowActions"] if "WFURL" in a["WFWorkflowActionParameters"]]
    assert urls == [V4 + p for p in ("/next", "/page")], "notes go to Unbubble and nowhere else"


if __name__ == "__main__":
    if len(sys.argv) != 2: sys.exit(__doc__)
    sc = build(); check(sc)
    with open(sys.argv[1], "wb") as f: plistlib.dump(sc, f, fmt=plistlib.FMT_BINARY)
    print(f"wrote {sys.argv[1]} (unsigned, {len(sc['WFWorkflowActions'])} actions)")
