#!/usr/bin/env python3
"""Unbubble Notes Export 2: Notes Export 1's format, sendable to the Unbubble iPhone app.

Notes Export 1 posts every note to https://api.unbubble.my, which suits the web pages
(unbubble.my/notes/app, unbubble.my/AI/app) but not the Unbubble app, whose exports never
leave the phone. Export 2 sends the same requests, with the same fields, to one of two places,
picked by its input:

  <token>            one line, as the web pages pass it: https://api.unbubble.my (as Export 1)
  <token>\\nlocal     two lines, as the Unbubble app passes it: http://127.0.0.1:47822, the
                     app's own receiver on the iPhone's loopback address. Nothing else is
                     reachable this way: the address is fixed in the Shortcut, never taken
                     from the input.

For each note (newest change first) it POSTs {title, body, folder, created, modified, total} to
<api>/shortcut/notes/v1/note with the token in X-Unbubble-Token, then POSTs /done.
New in 2: `total` (how many notes the Find returned; the API ignores it), and a reply carrying "stop": 1 ends the run there (the app's "Stop and use what
arrived"). The reply is compared as text, "x" + value is "x1", never by has-value
(an empty text has a value in Shortcuts).

Usage: build-notes-export-2.py <out.shortcut> [limit]   (unsigned; limit = a test copy that
reads only the newest N notes)
Then, on a Mac:  shortcuts sign --mode anyone --input <out.shortcut> --output "Unbubble Notes Export 2.shortcut"
NOTES_BUNDLE=com.apple.Notes builds a copy that runs on a Mac, for tests.
"""
import os
import plistlib
import sys
import uuid

NAME = "Unbubble Notes Export 2"
CLOUD = "https://api.unbubble.my"
LOCAL = "http://127.0.0.1:47822"
OBJ = "￼"
IS, GREATER = 4, 2
NOTES_BUNDLE = os.environ.get("NOTES_BUNDLE", "com.apple.mobilenotes")
P = {"name": "Name", "content": "Content", "folder": "Folder", "creationDate": "Creation Date", "modificationDate": "Modification Date"}


def U():
    return str(uuid.uuid4()).upper()


def action(ident, params):
    return {"WFWorkflowActionIdentifier": ident, "WFWorkflowActionParameters": {"UUID": U(), **params}}


def uid(a):
    return a["WFWorkflowActionParameters"]["UUID"]


def text(s):
    return {"Value": {"string": s}, "WFSerializationType": "WFTextTokenString"}


def var_ref(name):
    return {"VariableName": name, "Type": "Variable"}


def var_text(name):
    return {"Value": {"string": OBJ, "attachmentsByRange": {"{0, 1}": var_ref(name)}}, "WFSerializationType": "WFTextTokenString"}


def var_attach(name):
    return {"Value": var_ref(name), "WFSerializationType": "WFTextTokenAttachment"}


def output(a, name):
    return {"Value": {"OutputUUID": uid(a), "Type": "ActionOutput", "OutputName": name}, "WFSerializationType": "WFTextTokenAttachment"}


def output_text(a, name, before=""):
    return {"Value": {"string": before + OBJ, "attachmentsByRange": {f"{{{len(before)}, 1}}": {"OutputUUID": uid(a), "Type": "ActionOutput", "OutputName": name}}},
            "WFSerializationType": "WFTextTokenString"}


def setvar(a, out_name, var):
    return action("is.workflow.actions.setvariable", {"WFInput": output(a, out_name), "WFVariableName": var})


def set_text(value, var):
    t = action("is.workflow.actions.gettext", {"WFTextActionText": value if isinstance(value, dict) else text(value)})
    return [t, setvar(t, "Text", var)]


def when(variable, condition, then, otherwise=None, value=None):
    g = U()
    extra = {}
    if condition == IS:
        extra["WFConditionalActionString"] = text(value)
    if condition == GREATER:
        extra["WFNumberValue"] = str(value)
    head = action("is.workflow.actions.conditional", {"GroupingIdentifier": g, "WFControlFlowMode": 0, "WFCondition": condition,
                                                      "WFInput": {"Type": "Variable", "Variable": var_attach(variable)}, **extra})
    middle = ([action("is.workflow.actions.conditional", {"GroupingIdentifier": g, "WFControlFlowMode": 1})] + otherwise) if otherwise is not None else []
    return [head] + then + middle + [action("is.workflow.actions.conditional", {"GroupingIdentifier": g, "WFControlFlowMode": 2})]


def field(key, value):
    return {"WFItemType": 0, "WFKey": text(key), "WFValue": value}


def dict_value(items):
    return {"Value": {"WFDictionaryFieldValueItems": items}, "WFSerializationType": "WFDictionaryFieldValue"}


def post(path, items):
    url = {"Value": {"string": OBJ + path, "attachmentsByRange": {"{0, 1}": var_ref("API")}}, "WFSerializationType": "WFTextTokenString"}
    return action("is.workflow.actions.downloadurl", {
        "WFURL": url, "WFHTTPMethod": "POST", "WFHTTPBodyType": "JSON", "ShowHeaders": False,
        "WFHTTPHeaders": dict_value([field("X-Unbubble-Token", var_text("Token"))]),
        "WFJSONValues": dict_value(items),
    })


def build(limit=None):
    A = []
    # The token, and where to send: one line is the web, two lines the app.
    split = action("is.workflow.actions.text.split", {"WFTextSeparator": "New Lines", "text": {
        "Value": {"string": OBJ, "attachmentsByRange": {"{0, 1}": {"Type": "ExtensionInput"}}}, "WFSerializationType": "WFTextTokenString"}})
    first = action("is.workflow.actions.getitemfromlist", {"WFInput": var_attach("InputLines"), "WFItemSpecifier": "First Item"})
    count = action("is.workflow.actions.count", {"Input": var_attach("InputLines"), "WFCountType": "Items"})
    A += [split, setvar(split, "Split Text", "InputLines"), first, setvar(first, "Item from List", "Token"),
          count, setvar(count, "Count", "InputCount")]
    A += when("InputCount", GREATER, set_text(LOCAL, "API"), set_text(CLOUD, "API"), value=1)

    find = action(NOTES_BUNDLE + ".NoteEntity", {
        "AppIntentDescriptor": {"ActionRequiresAppInstallation": True, "BundleIdentifier": NOTES_BUNDLE,
                                "AppIntentIdentifier": "NoteEntity", "Name": "Notes", "TeamIdentifier": "0000000000"},
        "WFContentItemSortProperty": "modificationDate", "WFContentItemSortOrder": "Latest First",
        "WFContentItemLimitEnabled": bool(limit), "WFContentItemLimitNumber": limit or 100000,
    })
    A.append(find)
    # How many the Find returned, sent with every note so the app can say "12 of 340".
    total = action("is.workflow.actions.count", {"Input": output(find, "Notes"), "WFCountType": "Items"})
    A += [total, setvar(total, "Count", "Total")]

    g = U()
    A.append(action("is.workflow.actions.repeat.each", {"GroupingIdentifier": g, "WFControlFlowMode": 0, "WFInput": output(find, "Notes")}))

    def item(*props):
        agg = [{"Type": "WFPropertyVariableAggrandizement", "PropertyName": p} for p in props]
        return {"Value": {"string": OBJ, "attachmentsByRange": {"{0, 1}": {"Type": "Variable", "VariableName": "Repeat Item", "Aggrandizements": agg}}},
                "WFSerializationType": "WFTextTokenString"}

    dates = {}
    for prop in ("creationDate", "modificationDate"):
        d = action("is.workflow.actions.format.date", {"WFDateFormatStyle": "ISO 8601", "WFISO8601IncludeTime": True, "WFDate": item(P[prop])})
        dates[prop] = d
        A.append(d)
    note = post("/shortcut/notes/v1/note", [
        field("title", item(P["name"])),
        field("body", item(P["content"])),
        field("folder", item(P["folder"], P["name"])),
        field("created", output_text(dates["creationDate"], "Formatted Date")),
        field("modified", output_text(dates["modificationDate"], "Formatted Date")),
        field("total", var_text("Total")),
    ])
    stop = action("is.workflow.actions.getvalueforkey", {"WFInput": output(note, "Contents of URL"), "WFGetDictionaryValueType": "Value", "WFDictionaryKey": "stop"})
    A += [note, stop] + set_text(output_text(stop, "Dictionary Value", before="x"), "StopTag")
    A += when("StopTag", IS, [action("is.workflow.actions.exit", {})], value="x1")
    A.append(action("is.workflow.actions.repeat.each", {"GroupingIdentifier": g, "WFControlFlowMode": 2}))
    A.append(post("/shortcut/notes/v1/done", [field("version", text("2"))]))

    return {
        "WFWorkflowMinimumClientVersionString": "1113",
        "WFWorkflowMinimumClientVersion": 1113,
        "WFWorkflowIcon": {"WFWorkflowIconStartColor": 4292093695, "WFWorkflowIconGlyphNumber": 59446},
        "WFWorkflowClientVersion": "5037.0.19",
        "WFWorkflowOutputContentItemClasses": [],
        "WFWorkflowNoInputBehavior": {"Name": "WFWorkflowNoInputBehaviorShowError",
                                      "Parameters": {"Error": "Open Unbubble and tap Start notes export, or open unbubble.my/notes/app."}},
        "WFWorkflowHasOutputFallback": False,
        "WFWorkflowInputContentItemClasses": ["WFStringContentItem"],
        "WFWorkflowTypes": [],
        "WFWorkflowImportQuestions": [],
        "WFQuickActionSurfaces": [],
        "WFWorkflowHasShortcutInputVariables": True,
        "WFWorkflowActions": A,
    }


def check(sc):
    groups = {}
    for a in sc["WFWorkflowActions"]:
        p = a["WFWorkflowActionParameters"]
        if "GroupingIdentifier" in p:
            groups.setdefault(p["GroupingIdentifier"], []).append(p.get("WFControlFlowMode"))
    for g, modes in groups.items():
        assert modes[0] == 0 and modes[-1] == 2, f"group {g} is not closed: {modes}"
    flat = plistlib.dumps(sc).decode("utf-8", "replace")
    assert flat.count(LOCAL) == 1 and flat.count(CLOUD) == 1, "one fixed address each"
    for a in sc["WFWorkflowActions"]:
        p = a["WFWorkflowActionParameters"]
        if a["WFWorkflowActionIdentifier"].endswith("conditional") and p.get("WFControlFlowMode") == 0:
            assert p["WFCondition"] in (IS, GREATER), "only 'is' on tagged text and 'greater than' on a count"


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    limit = int(sys.argv[2]) if len(sys.argv) == 3 else None
    sc = build(limit)
    check(sc)
    with open(sys.argv[1], "wb") as f:
        plistlib.dump(sc, f, fmt=plistlib.FMT_BINARY)
    print(f"wrote {sys.argv[1]} (unsigned, {len(sc['WFWorkflowActions'])} actions)")
