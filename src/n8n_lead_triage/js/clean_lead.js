// Clean up the lead: one shape out of either trigger, and drop what should
// never become a row. Runs once for all items.
//
// build.py replaces the two __PLACEHOLDERS__ below with JSON from triage.py,
// so the prompt and the schema are written once, in Python, and tested there.
const STATIC_REQUEST = __STATIC_REQUEST__;
const SETTINGS = $('Settings').first().json;

// Double submits (an impatient second click, a page refresh) are dropped for a
// day. Workflow static data persists between production runs only, not
// between manual test runs in the editor.
const DAY_MS = 24 * 60 * 60 * 1000;
const memory = $getWorkflowStaticData('global');
memory.recent = memory.recent || {};
const now = Date.now();
for (const [key, at] of Object.entries(memory.recent)) {
  if (now - at > DAY_MS) delete memory.recent[key];
}

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function oneLine(value, max) {
  return String(value ?? '').replace(/\s+/g, ' ').trim().slice(0, max);
}

// FNV-1a: the Code node sandbox has no crypto module by default, and this
// only has to tell two submissions apart, not resist an attacker.
function fnv1a(text) {
  let h = 0x811c9dc5;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h.toString(16).padStart(8, '0');
}

const out = [];
for (const item of $input.all()) {
  const json = item.json;
  // A website posts JSON to the webhook, which puts it under `body`; the n8n
  // form uses its field labels ("Name", "Email") as keys.
  const raw = json.body && typeof json.body === 'object' ? json.body : json;
  const pick = (...keys) => {
    for (const k of keys) if (raw[k] !== undefined && raw[k] !== null && raw[k] !== '') return raw[k];
    return '';
  };

  const lead = {
    name: oneLine(pick('name', 'Name'), 200),
    email: oneLine(pick('email', 'Email'), 200).toLowerCase(),
    phone: oneLine(pick('phone', 'Phone'), 50),
    company: oneLine(pick('company', 'Company'), 200),
    message: String(pick('message', 'Message')).trim().slice(0, 5000),
    source: raw === json ? 'n8n form' : 'website',
  };

  // Nothing to act on: no message, or no way to answer it.
  const reachable = EMAIL.test(lead.email) || lead.phone.replace(/\D/g, '').length >= 7;
  if (!lead.message || !reachable) continue;

  const key = fnv1a(`${lead.email}|${lead.phone}|${lead.message.toLowerCase()}`);
  if (memory.recent[key]) continue;
  memory.recent[key] = now;

  // The honeypot: a field the website hides from people, which bots fill in.
  // A bot skips the Claude call entirely, so it costs nothing.
  const isBot = oneLine(pick('website', 'url'), 500) !== '';

  const text = [
    `Business: ${SETTINGS.business}`,
    '',
    ...['name', 'email', 'phone', 'company', 'message'].map((f) => `${f}: ${lead[f] || '(blank)'}`),
  ].join('\n');

  out.push({
    json: {
      ...lead,
      received_at: $now.toFormat('yyyy-MM-dd HH:mm'),
      lead_id: `${now.toString(36)}-${key}`,
      is_bot: isBot,
      anthropic_request: isBot
        ? null
        : { ...STATIC_REQUEST, messages: [{ role: 'user', content: text }] },
    },
  });
}
return out;
