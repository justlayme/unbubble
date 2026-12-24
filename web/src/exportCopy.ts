// The words for everything that can be chosen about an export. The helper describes each setting in a
// line for its command line; this is the same thing for somebody who has never seen one.
// helper/tests/test_interface.py fails when a setting has no entry here.

import type { AttachmentType, ExportFormat, Selection } from "./connect/protocol";

export interface SettingCopy {
  label: string;
  help?: string;
  choices?: Record<string, string>;
  /** Means something only while another setting of the same format has this value, or any when `is` is left out. */
  when?: { name: string; is?: unknown };
  unit?: string;
}

const ONE_OR_EACH = { one: "One for everything", per_conversation: "One for each conversation" };

export const SETTING_COPY: Record<string, SettingCopy> = {
  "pdf.preset": { label: "Start from", choices: { standard: "Everyday", court: "Court: numbered transcript, large type" } },
  "pdf.page_size": { label: "Paper", choices: { letter: "US Letter", a4: "A4", legal: "US Legal" } },
  "pdf.orientation": { label: "Direction", choices: { portrait: "Upright", landscape: "Sideways" } },
  "pdf.margin": { label: "Margins", unit: "inches" },
  "pdf.binding": { label: "Extra room on the left", help: "For holes or a binding.", unit: "inches" },
  "pdf.columns": { label: "Columns", choices: { 1: "One", 2: "Two, saves paper" } },
  "pdf.layout": { label: "Messages as", choices: { bubbles: "Bubbles, as on the phone", transcript: "A numbered transcript" } },
  "pdf.colors": {
    label: "Color",
    choices: { ink: "Dark and light", color: "Blue and green", black_and_white: "Black and white, for copying and faxing" },
  },
  "pdf.text_size": { label: "Text size", unit: "points" },
  "pdf.header": { label: "Text at the top of every page" },
  "pdf.footer": { label: "Text at the bottom of every page" },
  "pdf.exhibit": { label: "Exhibit label", help: "In a box at the top right of every page, for example Exhibit A." },
  "pdf.source_line": { label: "Say on every page where it comes from", help: "The conversation, the device, and when it was exported." },
  "pdf.page_numbers": { label: "Page numbers", choices: { of_total: "Page 3 of 240", plain: "Page 3", none: "None" } },
  "pdf.first_page": { label: "First page number" },
  "pdf.bates": { label: "Bates numbers", help: "Numbers every page of the whole export in one row, at the bottom right." },
  "pdf.bates_prefix": { label: "Before each Bates number", help: "For example SMITH-", when: { name: "bates", is: true } },
  "pdf.bates_start": { label: "First Bates number", when: { name: "bates", is: true } },
  "pdf.bates_digits": { label: "Digits of a Bates number", when: { name: "bates", is: true } },
  "pdf.front": { label: "People, dates and counts", choices: { heading: "Above the first message", page: "On a cover page" } },
  "pdf.names": {
    label: "Names",
    choices: { short: "In groups, when the speaker changes", every: "On every message", address: "On every message, with the number" },
  },
  "pdf.message_time": {
    label: "Time on every message",
    choices: { time: "Time, under a heading for each day", date: "Date and time", exact: "Exact, with seconds and UTC offset" },
  },
  "pdf.numbers": { label: "Message numbers", help: "The same number in every format. A transcript always has them." },
  "pdf.receipts": { label: "Delivered and read times", help: "Where Messages stored them." },
  "pdf.edits": { label: "Earlier wordings of edited messages" },
  "pdf.photos": {
    label: "Photos",
    choices: { inline: "In their place", large: "In their place, large", appendix: "At the end, with message numbers", none: "Leave out" },
  },
  "pdf.photos_per_page": { label: "Photos on a page", when: { name: "photos", is: "appendix" } },
  "pdf.files": { label: "Files", choices: { per_conversation: "A PDF for each conversation", combined: "One PDF for everything" } },
  "pdf.by_month": { label: "A new file for each month", when: { name: "files", is: "per_conversation" } },
  "pdf.max_pages": { label: "At most this many pages in a file", help: "Leave empty for no limit." },
  "pdf.max_mb": { label: "At most this large", help: "Leave empty for no limit.", unit: "MB" },

  "xlsx.files": { label: "Workbooks", choices: ONE_OR_EACH },
  "xlsx.sheets": {
    label: "Messages",
    choices: { one: "All on one sheet", per_conversation: "A sheet for each conversation" },
    when: { name: "files", is: "one" },
  },
  "xlsx.pictures": { label: "Small pictures of the photos", help: "On the sheet of attachments." },

  "csv.files": { label: "Files", choices: ONE_OR_EACH },
  "csv.delimiter": {
    label: "Between the columns",
    help: "Excel expects a semicolon where the comma is the decimal sign.",
    choices: { comma: "Comma", semicolon: "Semicolon", tab: "Tab" },
  },
  "csv.columns": { label: "Columns" },
  "csv.header": { label: "Names of the columns in the first row" },
  "csv.quote_all": { label: "Quotation marks around every cell" },
  "csv.guard_formulas": {
    label: "Guard against formulas",
    help: "Puts an apostrophe before text that a spreadsheet would run. Without it, opening the file can run what somebody sent you.",
  },

  "txt.files": { label: "Files", choices: ONE_OR_EACH },
  "txt.fields": {
    label: "About each message",
    choices: {
      time: "Time", sender: "Sender", address: "Their number or address", line: "Your number or address", service: "iMessage, SMS or RCS",
      id: "Message number", subject: "Subject", text: "Text", attachments: "Attachments", reply: "What a reply answers",
      reactions: "Reactions", edits: "Edits", effect: "Effects", status: "Delivered and read", notes: "Notes on anything unusual",
    },
  },

  "rsmf.split": {
    label: "A file for each",
    choices: { day: "Conversation and day", week: "Conversation and week", month: "Conversation and month", conversation: "Whole conversation" },
  },
  "rsmf.max_events": { label: "At most this many messages in a file", help: "Relativity advises at most 10,000." },
  "rsmf.custodian": { label: "Custodian", help: "The person whose messages these are, as the review system should name them." },

  "attachments.names": {
    label: "File names start with",
    choices: { date_sender: "Date and sender", date: "Date", original: "Nothing, only the original name" },
  },
  "attachments.sha256": { label: "SHA-256 of each file in the index" },

  "evidence.prepared_by": { label: "Prepared by", help: "Left empty, the record has a line to fill in by hand." },
  "evidence.reference": { label: "Case or matter number" },
  "evidence.note": { label: "Remark" },
  "evidence.personal_details": {
    label: "Details that identify the phone",
    help: "Serial number, phone number, IMEI and the like. They are only in the evidence files.",
  },
  "evidence.declaration": { label: "Draft declaration", help: "With blanks, for a lawyer to review." },
  "evidence.package": { label: "One ZIP of everything, with its own hash", help: "Takes as much space again." },
  "evidence.sign_certificate": { label: "Sign the PDFs", help: "With a certificate of yours, a .p12 or .pfx file." },
  "evidence.sign_password": { label: "Password of the certificate", help: "Used once, never saved.", when: { name: "sign_certificate" } },
};

/** Settings in the order and groups in which they are shown. A format that isn't here has one group. */
export const SETTING_GROUPS: Partial<Record<ExportFormat, { title: string; names: string[] }[]>> = {
  pdf: [
    { title: "Look", names: ["preset", "layout", "colors", "text_size", "front"] },
    { title: "Paper", names: ["page_size", "orientation", "columns", "margin", "binding"] },
    { title: "On every message", names: ["names", "message_time", "numbers", "receipts", "edits"] },
    { title: "Photos", names: ["photos", "photos_per_page"] },
    {
      title: "On every page",
      names: ["exhibit", "header", "footer", "page_numbers", "first_page", "source_line", "bates", "bates_prefix", "bates_start", "bates_digits"],
    },
    { title: "Files", names: ["files", "by_month", "max_pages", "max_mb"] },
  ],
};

/** Asked for near the top of an export with an evidence record. */
export const CASE_SETTINGS = [
  "evidence.reference", "evidence.prepared_by", "rsmf.custodian", "pdf.exhibit", "pdf.bates", "pdf.bates_prefix", "pdf.bates_start", "pdf.bates_digits",
];

/** Belongs to one case or person, so it is never remembered for the next export. */
export const NOT_REMEMBERED = new Set([
  "pdf.header", "pdf.footer", "pdf.exhibit", "pdf.first_page", "pdf.bates", "pdf.bates_prefix", "pdf.bates_start", "rsmf.custodian",
  "evidence.reference", "evidence.prepared_by", "evidence.note", "evidence.sign_certificate", "evidence.sign_password",
]);

export const ATTACHMENT_COPY: Record<AttachmentType | "any", string> = {
  any: "Any attachment", photo: "Photos", video: "Videos", audio: "Audio", document: "Documents", contact: "Contact cards",
  location: "Locations", sticker: "Stickers", other: "Other files",
};

export const SEARCH_IN_COPY: Record<NonNullable<Selection["search_in"]>[number], string> = {
  text: "Messages", subject: "Subjects", event: "Updates, such as who joined", earlier: "Earlier wordings of edited messages", files: "Names of files",
};

/** "settings.pdf.margin" as the person knows it. */
export function nameOf(where: unknown): string | null {
  return typeof where === "string" ? SETTING_COPY[where.replace(/^settings\./, "")]?.label ?? null : null;
}
