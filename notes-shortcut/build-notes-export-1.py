#!/usr/bin/env python3
"""Unbubble Notes Export 1: sends every Apple Note to the Unbubble Notes / Lect API.

Run from unbubble.my/notes/app (or unbubble.my/AI/app) with a one-run token as
its input. For each note it reads Name, Body, Folder, Creation Date and Last
Modified Date and POSTs them to https://api.unbubble.my/shortcut/notes/v1/note
with the token in X-Unbubble-Token, then POSTs /done. The page that opened it
comes back through the run link's x-success.

Usage: build-notes-export-1.py <out.shortcut>    (unsigned)
Then, on a Mac:  shortcuts sign --mode anyone --input <out.shortcut> --output "Unbubble Notes Export 1.shortcut"

Unverified on a device as of 2026-12-01: the Notes action identifiers below
(is.workflow.actions.filter.notes, is.workflow.actions.properties.note) and
their property names follow Apple's Shortcuts format but have not been run.
Open the signed file on an iPhone and check one note arrives before publishing.
"""
import plistlib
import sys
import uuid

API = "https://api.unbubble.my"
OBJ = "￼"
# iPhone Notes. NOTES_BUNDLE=com.apple.Notes builds a copy for testing on a Mac.
NOTES_BUNDLE = __import__("os").environ.get("NOTES_BUNDLE", "com.apple.mobilenotes")
# How the Shortcut names NoteEntity properties (PROPS=ids uses the raw identifiers).
P = ({k: k for k in ("name", "content", "folder", "creationDate", "modificationDate")} if __import__("os").environ.get("PROPS") == "ids"
     else {"name": "Name", "content": "Content", "folder": "Folder", "creationDate": "Creation Date", "modificationDate": "Modification Date"})


def U():
    return str(uuid.uuid4()).upper()


def action(ident, params):
    return {"WFWorkflowActionIdentifier": ident, "WFWorkflowActionParameters": {"UUID": U(), **params}}


def uid(a):
    return a["WFWorkflowActionParameters"]["UUID"]


def text(s):
    return {"Value": {"string": s}, "WFSerializationType": "WFTextTokenString"}


def var_text(name):
    return {"Value": {"string": OBJ, "attachmentsByRange": {"{0, 1}": {"VariableName": name, "Type": "Variable"}}},
            "WFSerializationType": "WFTextTokenString"}


def out_text(a, name):
    return {"Value": {"string": OBJ, "attachmentsByRange": {"{0, 1}": {"OutputUUID": uid(a), "Type": "ActionOutput", "OutputName": name}}},
            "WFSerializationType": "WFTextTokenString"}


def out_attach(a, name):
    return {"Value": {"OutputUUID": uid(a), "Type": "ActionOutput", "OutputName": name}, "WFSerializationType": "WFTextTokenAttachment"}


def repeat_item():
    return {"Value": {"Type": "Variable", "VariableName": "Repeat Item"}, "WFSerializationType": "WFTextTokenAttachment"}


def setvar(a, name, var):
    return action("is.workflow.actions.setvariable", {"WFInput": out_attach(a, name), "WFVariableName": var})


def field(key, value, item_type=0):
    return {"WFItemType": item_type, "WFKey": text(key), "WFValue": value}


def dict_value(items):
    return {"Value": {"WFDictionaryFieldValueItems": items}, "WFSerializationType": "WFDictionaryFieldValue"}


def post(path, items):
    url = {"Value": {"string": OBJ + path, "attachmentsByRange": {"{0, 1}": {"VariableName": "API", "Type": "Variable"}}},
           "WFSerializationType": "WFTextTokenString"}
    return action("is.workflow.actions.downloadurl", {
        "WFURL": url, "WFHTTPMethod": "POST", "WFHTTPBodyType": "JSON", "ShowHeaders": True,
        "WFHTTPHeaders": dict_value([field("X-Unbubble-Token", var_text("Token"))]),
        "WFJSONValues": dict_value(items),
    })


def build(limit=None):
    A = []
    token = action("is.workflow.actions.gettext", {"WFTextActionText": {"Value": {"string": OBJ, "attachmentsByRange": {"{0, 1}": {"Type": "ExtensionInput"}}}, "WFSerializationType": "WFTextTokenString"}})
    A += [token, setvar(token, "Text", "Token")]
    api = action("is.workflow.actions.gettext", {"WFTextActionText": text(API)})
    A += [api, setvar(api, "Text", "API")]

    find_params = {
        "AppIntentDescriptor": {"ActionRequiresAppInstallation": True, "BundleIdentifier": NOTES_BUNDLE,
                                "AppIntentIdentifier": "NoteEntity", "Name": "Notes", "TeamIdentifier": "0000000000"},
        "WFContentItemSortProperty": "modificationDate", "WFContentItemSortOrder": "Latest First",
        "WFContentItemLimitEnabled": bool(limit), "WFContentItemLimitNumber": limit or 100000,
    }
    find = action(NOTES_BUNDLE + ".NoteEntity", find_params)
    A.append(find)

    g = U()
    A.append(action("is.workflow.actions.repeat.each", {"GroupingIdentifier": g, "WFControlFlowMode": 0, "WFInput": out_attach(find, "Notes")}))

    def item(*props):
        agg = [{"Type": "WFPropertyVariableAggrandizement", "PropertyName": p} for p in props]
        return {"Value": {"string": OBJ, "attachmentsByRange": {"{0, 1}": {"Type": "Variable", "VariableName": "Repeat Item", "Aggrandizements": agg}}},
                "WFSerializationType": "WFTextTokenString"}

    dates = {}
    for prop in ("creationDate", "modificationDate"):
        d = action("is.workflow.actions.format.date", {"WFDateFormatStyle": "ISO 8601", "WFISO8601IncludeTime": True, "WFDate": item(P[prop])})
        dates[prop] = d
        A.append(d)
    A.append(post("/shortcut/notes/v1/note", [
        field("title", item(P["name"])),
        field("body", item(P["content"])),
        field("folder", item(P["folder"], P["name"])),
        field("created", out_text(dates["creationDate"], "Formatted Date")),
        field("modified", out_text(dates["modificationDate"], "Formatted Date")),
    ]))
    A.append(action("is.workflow.actions.repeat.each", {"GroupingIdentifier": g, "WFControlFlowMode": 2}))
    A.append(post("/shortcut/notes/v1/done", [field("version", text("1"))]))

    return {
        "WFWorkflowMinimumClientVersionString": "1113",
        "WFWorkflowMinimumClientVersion": 1113,
        "WFWorkflowIcon": {"WFWorkflowIconStartColor": 4292093695, "WFWorkflowIconGlyphNumber": 59446},
        "WFWorkflowClientVersion": "5037.0.19",
        "WFWorkflowOutputContentItemClasses": [],
        "WFWorkflowNoInputBehavior": {"Name": "WFWorkflowNoInputBehaviorShowError",
                                      "Parameters": {"Error": "Open unbubble.my/notes/app and tap Export my notes to start."}},
        "WFWorkflowHasOutputFallback": False,
        "WFWorkflowInputContentItemClasses": ["WFStringContentItem"],
        "WFWorkflowTypes": [],
        "WFWorkflowImportQuestions": [],
        "WFQuickActionSurfaces": [],
        "WFWorkflowHasShortcutInputVariables": True,
        "WFWorkflowActions": A,
    }


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    limit = int(sys.argv[2]) if len(sys.argv) == 3 else None  # a test copy that reads only N notes
    with open(sys.argv[1], "wb") as f:
        plistlib.dump(build(limit), f, fmt=plistlib.FMT_BINARY)
    print(f"wrote {sys.argv[1]} (unsigned)")
