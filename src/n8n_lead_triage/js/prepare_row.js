// Prepare the row: the lead plus Claude's verdict, in the sheet's column
// order. Runs once for all items, and receives three kinds of input:
//   - a bot caught by the honeypot (the lead itself, is_bot true),
//   - Claude's answer (an Anthropic Messages API response),
//   - a failed Claude call (n8n's error output).
// Whatever happened, the lead is saved: a failed or refused triage becomes
// "unreviewed", which also sends the alert, so no lead is lost silently.
const COLUMNS = __COLUMNS__;
const LABELS = __LABELS__;

const out = [];
const items = $input.all();
for (let i = 0; i < items.length; i++) {
  const json = items[i].json;
  // The Claude answer replaces the item, so find the lead it was asked about.
  const lead = json.lead_id ? json : $('Clean up the lead').itemMatching(i).json;

  let verdict = { label: 'unreviewed', summary: '', reason: '', suggested_reply: '', model: '' };
  if (json.is_bot) {
    verdict = {
      label: 'spam',
      summary: 'A hidden form field was filled in, which people never see.',
      reason: 'honeypot: a bot, not checked by Claude',
      suggested_reply: '',
      model: '',
    };
  } else if (Array.isArray(json.content)) {
    if (json.stop_reason === 'refusal') {
      verdict.reason = 'Claude declined to label this lead; read it yourself';
    } else {
      const block = json.content.find((b) => b.type === 'text');
      try {
        const parsed = JSON.parse(block.text);
        if (!LABELS.includes(parsed.label)) throw new Error(`unknown label ${parsed.label}`);
        verdict = { ...parsed, model: json.model || '' };
      } catch (e) {
        verdict.reason = `Claude's answer could not be read (${e.message}); read it yourself`;
      }
    }
  } else {
    const detail = json.error?.message || json.error || 'no response';
    verdict.reason = `Claude could not be reached (${String(detail).slice(0, 200)}); read it yourself`;
  }

  const row = { ...lead, ...verdict };
  out.push({
    json: Object.fromEntries(COLUMNS.map((c) => [c, row[c] ?? ''])),
    pairedItem: { item: i },
  });
}
return out;
