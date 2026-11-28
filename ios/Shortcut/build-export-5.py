#!/usr/bin/env python3
"""Unbubble Export 5: the shipped Export 4 (build-export-fixed.py 4, identical to its iCloud copy
f541b52427274f3895f7217b882f6b46), changed in how Recent chats lists the chats.

Export 3/4 listed recent chats with an unfiltered Find Conversation (latest first, limit 50).
On a phone with a long chat history that Find fails the moment Recent chats is tapped, while
Search by name, the same Find with a name filter, works (owner, 2026-11-12; Grey Mirror 21 had
already cut the same Find from 500 to 50 for the same failure).

Export 5 (the design first built for the Textimony Import Shortcut, also in Grey Mirror Import 23):
  1. Recent chats reads recent *messages* instead, with the date filter every window already
     uses: the last 2 days (up to 50) and the last 30 days (up to 50; owner, 2026-11-15). It posts their
     conversation names and dates to the app's /chats, which answers the distinct names, most
     recent first, and the reader picks one with Choose from List.
  2. The pick is a name, so the run carries on as a restart does: no recipients read and no
     last-active read (both need the chat entity). The app catches a group from its senders,
     as on iOS 26, and takes the start day from the chat's newest message in the list.
  3. /chats is tried three times, 5 s apart; with nothing back the reader is told to choose
     Search by name.
  4. The reply's count is compared as text ("x" + value): an If comparing a Dictionary Value
     as a number stops Shortcuts ("Please choose a value for each parameter", Grey Mirror v7).
The name it restarts itself by becomes Unbubble Export 5.

Usage: build-export-5.py <out.shortcut>   (unsigned; sign with `shortcuts sign`)
"""
import copy, os, plistlib, subprocess, sys, tempfile, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
with tempfile.TemporaryDirectory() as tmp:
    built = os.path.join(tmp, 'export-4.plist')
    subprocess.run([sys.executable, os.path.join(HERE, 'build-export-fixed.py'), '4', built], check=True, stdout=subprocess.DEVNULL)
    src = plistlib.load(open(built, 'rb'))
A = src['WFWorkflowActions']
OBJ = '￼'
IS, GREATER, HAS_VALUE, NO_VALUE = 4, 2, 100, 101
DAY = 16  # NSCalendarUnitDay, as Shortcuts stores "is in the last N days"
VERSION = '5'


def U(): return str(uuid.uuid4()).upper()
def action(ident, params): return {'WFWorkflowActionIdentifier': ident, 'WFWorkflowActionParameters': {'UUID': U(), **params}}
def uid(a): return a['WFWorkflowActionParameters']['UUID']
def output(a, name): return {'Value': {'OutputUUID': uid(a), 'Type': 'ActionOutput', 'OutputName': name}, 'WFSerializationType': 'WFTextTokenAttachment'}
def output_text(a, name, before=''):
    return {'Value': {'string': before + OBJ, 'attachmentsByRange': {f'{{{len(before)}, 1}}': {'OutputUUID': uid(a), 'Type': 'ActionOutput', 'OutputName': name}}},
            'WFSerializationType': 'WFTextTokenString'}
def text(s): return {'Value': {'string': s}, 'WFSerializationType': 'WFTextTokenString'}
def var_ref(name, *props):
    ref = {'VariableName': name, 'Type': 'Variable'}
    if props: ref['Aggrandizements'] = [{'Type': 'WFPropertyVariableAggrandizement', 'PropertyName': p} for p in props]
    return ref
def var_text(name, *props): return {'Value': {'string': OBJ, 'attachmentsByRange': {'{0, 1}': var_ref(name, *props)}}, 'WFSerializationType': 'WFTextTokenString'}
def var_attach(name, *props): return {'Value': var_ref(name, *props), 'WFSerializationType': 'WFTextTokenAttachment'}
def var_input(name): return {'Type': 'Variable', 'Variable': var_attach(name)}
def setvar(a, out_name, var): return action('is.workflow.actions.setvariable', {'WFInput': output(a, out_name), 'WFVariableName': var})
def setvar_ref(name, var, *props): return action('is.workflow.actions.setvariable', {'WFInput': var_attach(name, *props), 'WFVariableName': var})
def set_text(value, name):
    t = action('is.workflow.actions.gettext', {'WFTextActionText': value if isinstance(value, dict) else text(value)})
    return [t, setvar(t, 'Text', name)]
def set_number(value, name):
    n = action('is.workflow.actions.number', {'WFNumberActionNumber': str(value)})
    return [n, setvar(n, 'Number', name)]
def when(variable, condition, then, otherwise=None, value=None):
    g = U()
    extra = {}
    if condition == IS: extra['WFConditionalActionString'] = text(value)
    if condition == GREATER: extra['WFNumberValue'] = str(value)
    head = action('is.workflow.actions.conditional', {'GroupingIdentifier': g, 'WFControlFlowMode': 0, 'WFCondition': condition, 'WFInput': var_input(variable), **extra})
    middle = ([action('is.workflow.actions.conditional', {'GroupingIdentifier': g, 'WFControlFlowMode': 1})] + otherwise) if otherwise is not None else []
    return [head] + then + middle + [action('is.workflow.actions.conditional', {'GroupingIdentifier': g, 'WFControlFlowMode': 2})]
def alert(message):
    return action('is.workflow.actions.alert', {'WFAlertActionTitle': 'Unbubble', 'WFAlertActionMessage': text(message), 'WFAlertActionCancelButtonShown': False})
def params(i): return A[i]['WFWorkflowActionParameters']
def ident(i): return A[i]['WFWorkflowActionIdentifier']
def name_of(i): return params(i).get('WFVariableName')
def find(pred, what):
    hits = [i for i, a in enumerate(A) if pred(a['WFWorkflowActionIdentifier'], a['WFWorkflowActionParameters'])]
    assert len(hits) == 1, f'{what}: {len(hits)} matches'
    return hits[0]
def group_end(i):
    g = params(i)['GroupingIdentifier']
    return find(lambda _i, p: p.get('GroupingIdentifier') == g and p.get('WFControlFlowMode') == 2, f'end of group at {i}')


# --- the parts being changed, found by content so a different source fails loudly ---
RESUME_INIT = find(lambda i, p: i.endswith('setvariable') and p.get('WFVariableName') == 'ResumeName'
                   and p.get('WFInput', {}).get('Value', {}).get('OutputName') == 'Text', 'ResumeName init')
MENU = find(lambda i, p: p.get('WFMenuItems') == ['Recent chats', 'Search by name'], 'menu')
RECENT_CASE = find(lambda i, p: p.get('WFMenuItemTitle') == 'Recent chats', 'Recent chats case')
assert ident(RECENT_CASE + 1) == 'com.apple.MobileSMS.ConversationEntity' and 'WFContentItemFilter' not in params(RECENT_CASE + 1), 'Recent Find moved'
assert params(RECENT_CASE + 1)['WFContentItemSortProperty'] == 'dateLastActive', 'Recent Find changed'
assert name_of(RECENT_CASE + 2) == 'Convs', 'Recent Convs moved'
assert params(RECENT_CASE + 3).get('WFMenuItemTitle') == 'Search by name', 'Search case moved'
MENU_END = group_end(MENU)
PICK_COUNT = MENU_END + 1
assert ident(PICK_COUNT).endswith('.count') and params(PICK_COUNT)['Input']['Value']['VariableName'] == 'Convs', 'pick count moved'
PICK_IF = PICK_COUNT + 2
assert ident(PICK_IF).endswith('conditional') and params(PICK_IF)['WFInput']['Variable']['Value']['VariableName'] == 'ConvCount', 'pick if moved'
PICK_END = group_end(PICK_IF)
NAME_ONLY_IF = find(lambda i, p: i.endswith('conditional') and p.get('WFControlFlowMode') == 0
                    and p.get('WFInput', {}).get('Variable', {}).get('Value', {}).get('VariableName') == 'NameOnly', 'reads skipped on NameOnly')
CHATNAME_FROM_RESUME = find(lambda i, p: i.endswith('gettext') and p.get('WFTextActionText', {}).get('Value', {}).get('attachmentsByRange', {}).get('{0, 1}', {}).get('VariableName') == 'ResumeName', 'ChatName from ResumeName')
RESTART_IF = CHATNAME_FROM_RESUME - 1
assert ident(RESTART_IF).endswith('conditional') and params(RESTART_IF)['WFInput']['Variable']['Value']['VariableName'] == 'InputCount', 'restart block moved'
RESTART_END = group_end(RESTART_IF)
NETWORK = find(lambda i, p: i.endswith('downloadurl') and 'WFJSONValues' in p and any(
    it['WFKey']['Value']['string'] == 'conversationName' for it in p['WFJSONValues']['Value']['WFDictionaryFieldValueItems']), 'the run network action')
WINDOW_FIND = find(lambda i, p: i == 'com.apple.MobileSMS.MessageEntity', 'window Find')
RELAUNCH = find(lambda i, p: i.endswith('gettext') and 'run-shortcut' in p.get('WFTextActionText', {}).get('Value', {}).get('string', ''), 'restart link')
assert RESUME_INIT < MENU < PICK_END < RESTART_IF < NAME_ONLY_IF < NETWORK, 'order changed'

# --- Recent chats from recent messages --------------------------------------------------
def recent_find(days, limit, var):
    f = action('com.apple.MobileSMS.MessageEntity', {
        'AppIntentDescriptor': copy.deepcopy(params(WINDOW_FIND)['AppIntentDescriptor']),
        'WFContentItemLimitEnabled': True, 'WFContentItemLimitNumber': limit,
        'WFContentItemSortProperty': 'date', 'WFContentItemSortOrder': 'Latest First',
        'WFContentItemFilter': {'Value': {'WFActionParameterFilterPrefix': 1, 'WFContentPredicateBoundedDate': False,
            'WFActionParameterFilterTemplates': [{'Operator': 1001, 'Property': 'date', 'Removable': True,
                                                  'Values': {'Number': days, 'Unit': DAY}}]},
            'WFSerializationType': 'WFContentPredicateTableTemplate'}})
    names = action('is.workflow.actions.text.combine', {'WFTextSeparator': 'Custom', 'WFTextCustomSeparator': '␞', 'text': var_attach(var + 'NL')})
    dates = action('is.workflow.actions.format.date', {'WFDateFormatStyle': 'ISO 8601', 'WFISO8601IncludeTime': True, 'WFDate': var_text(var, 'date')})
    dates_text = action('is.workflow.actions.text.combine', {'WFTextSeparator': 'Custom', 'WFTextCustomSeparator': '␞', 'text': var_attach(var + 'DL')})
    return [f, setvar(f, 'Message', var), setvar_ref(var, var + 'NL', 'conversation', 'displayName'),
            names, setvar(names, 'Combined Text', var + 'N'),
            dates, setvar(dates, 'Formatted Date', var + 'DL'), dates_text, setvar(dates_text, 'Combined Text', var + 'D')]

# /chats: a copy of the run's network action (same receiver and token header), its own body.
chats = copy.deepcopy(A[NETWORK])
cp = chats['WFWorkflowActionParameters']
cp['UUID'] = U()
cp['WFURL'] = {'Value': {'string': OBJ + '/chats', 'attachmentsByRange': {'{0, 1}': var_ref('API')}}, 'WFSerializationType': 'WFTextTokenString'}
def field(key, var): return {'WFItemType': 0, 'WFKey': text(key), 'WFValue': var_text(var)}
cp['WFJSONValues'] = {'Value': {'WFDictionaryFieldValueItems': [
    field('n2', 'R2N'), field('d2', 'R2D'), field('n30', 'R30N'), field('d30', 'R30D'),
    {'WFItemType': 0, 'WFKey': text('shortcutVersion'), 'WFValue': text(VERSION)}]}, 'WFSerializationType': 'WFDictionaryFieldValue'}
count = action('is.workflow.actions.getvalueforkey', {'WFInput': output(chats, 'Contents of URL'), 'WFGetDictionaryValueType': 'Value', 'WFDictionaryKey': 'count'})
listed = action('is.workflow.actions.getvalueforkey', {'WFInput': output(chats, 'Contents of URL'), 'WFGetDictionaryValueType': 'Value', 'WFDictionaryKey': 'list'})
count_tag = action('is.workflow.actions.gettext', {'WFTextActionText': output_text(count, 'Dictionary Value', before='x')})
retry = action('is.workflow.actions.repeat.count', {'GroupingIdentifier': U(), 'WFControlFlowMode': 0, 'WFRepeatCount': 3})
retry_end = action('is.workflow.actions.repeat.count', {'GroupingIdentifier': retry['WFWorkflowActionParameters']['GroupingIdentifier'], 'WFControlFlowMode': 2})
attempt = when('RecentTag', IS,
               [chats, count, count_tag, setvar(count_tag, 'Text', 'RecentTag'), listed] + set_text(output_text(listed, 'Dictionary Value'), 'RecentList')
               + when('RecentTag', IS, [action('is.workflow.actions.delay', {'WFDelayTime': 5})], value='x'),
               value='x')
split = action('is.workflow.actions.text.split', {'text': var_text('RecentList'), 'WFTextSeparator': 'New Lines'})
choose = action('is.workflow.actions.choosefromlist', {'WFInput': var_attach('RecentNames'), 'WFChooseFromListActionPrompt': 'Pick the conversation to export.'})
picked = ([split, setvar(split, 'Split Text', 'RecentNames'), choose, setvar(choose, 'Chosen Item', 'RecentName')]
          + set_text('1', 'RecentPick') + set_number(1, 'Picked'))
recent = (recent_find(2, 50, 'R2') + recent_find(30, 50, 'R30')
          + set_text('x', 'RecentTag') + [retry] + attempt + [retry_end]
          + when('RecentTag', IS, [alert('Recent chats did not load. Choose Search by name and type the name as it appears in Messages.')],
                 when('RecentTag', IS, [alert('No recent conversations came back. Choose Search by name and type the name as it appears in Messages.')],
                      picked, value='x0'),
                 value='x'))

# --- assemble ---------------------------------------------------------------------------
out = []
for i, a in enumerate(A):
    if i in (RECENT_CASE + 1, RECENT_CASE + 2):
        if i == RECENT_CASE + 1: out += recent
        continue
    if i == PICK_COUNT:
        # A Recent pick is made already: the Convs list and its picker are Search by name's.
        out += when('RecentPick', IS, [], [copy.deepcopy(x) for x in A[PICK_COUNT:PICK_END + 1]], value='1')
        continue
    if PICK_COUNT < i <= PICK_END:
        continue
    if i == MENU:
        out += set_text('0', 'RecentPick')
    a = copy.deepcopy(a)
    p = a['WFWorkflowActionParameters']
    if i == NETWORK:
        items = p['WFJSONValues']['Value']['WFDictionaryFieldValueItems']
        version = [item for item in items if item['WFKey']['Value']['string'] == 'shortcutVersion']
        assert len(version) == 1, 'version field moved'
        version[0]['WFValue'] = text(VERSION)
    if i == RELAUNCH:
        link = p['WFTextActionText']['Value']
        old, new = 'name=Unbubble%20Export%204&', 'name=Unbubble%20Export%205&'
        assert link['string'].count(old) == 1 and len(old) == len(new), 'relaunch link moved'
        link['string'] = link['string'].replace(old, new)  # same length: the attachment range holds
        (key,) = link['attachmentsByRange']
        at = len(link['string'][:link['string'].index(OBJ)].encode('utf-16-le')) // 2
        assert key == f'{{{at}, 1}}', f'restart link input {key} is not on its placeholder ({at})'
    out.append(a)
    if i == RESUME_INIT:
        out += set_text('0', 'RecentPick') + set_text('', 'RecentName')
    if i == RESTART_END:
        # A Recent pick runs name-only, as a restart does: ChatName from the list, no entity reads.
        out += when('RecentPick', IS, set_text(var_text('RecentName'), 'ChatName') + set_text('1', 'NameOnly'), value='1')

sc = {k: copy.deepcopy(v) for k, v in src.items() if k != 'WFWorkflowActions'}
sc['WFWorkflowActions'] = out

# --- checks -----------------------------------------------------------------------------
flat = plistlib.dumps(sc).decode('utf-8', 'replace')
assert 'Export%204' not in flat and 'Export 4' not in flat, 'a reference to Export 4 is left'
assert flat.count('name=Unbubble%20Export%205&') == 1, 'restart link'
groups = {}
for a in out:
    p = a['WFWorkflowActionParameters']
    if 'GroupingIdentifier' in p: groups.setdefault(p['GroupingIdentifier'], []).append(p.get('WFControlFlowMode'))
for g, modes in groups.items():
    assert modes[0] == 0 and modes[-1] == 2, f'group {g} is not closed: {modes}'
for a in out:
    p = a['WFWorkflowActionParameters']
    if a['WFWorkflowActionIdentifier'] == 'com.apple.MobileSMS.ConversationEntity':
        assert 'WFContentItemFilter' in p, 'an unfiltered Find Conversation is left'
    if a['WFWorkflowActionIdentifier'].endswith('conditional') and p.get('WFCondition') in (0, 1, 2, 3):
        name = p['WFInput']['Variable']['Value'].get('VariableName')
        assert name not in ('RecentTag', 'RecentList', 'RecentCount'), f'{name} compared as a number'

with open(sys.argv[1], 'wb') as handle:
    plistlib.dump(sc, handle, fmt=plistlib.FMT_BINARY)
print(f'Unbubble Export {VERSION}: {len(out)} actions (Export 4 had {len(A)})')
