// The construction page's only HTTP boundary. Presentation code consumes the
// browser Response objects without owning request construction or JSON encoding.
export const state = {
  current: null,
  templateDraft: null,
  templateInitial: null,
  templateMode: false,
  templateDirty: false,
  sheetOpen: false,
  sheetKind: null,
  armedFlexId: null,
  latestSuggestRequest: 0,
  // Unsaved form input kept in memory, keyed by the form that would save it:
  // "item:<id>", "new:<kind>" or "bounds:<which>" (session-page.js). Never
  // persisted to the server or across a page reload (user stories 14-17).
  unsaved: {},
  // Set the first time Submit is pressed. Drives the lasting blocker list:
  // nothing shows before a Submit attempt, and it resets once the list
  // reaches zero so the page is back to its pre-Submit state.
  submitAttempted: false
};

export function request(path, { method = "GET", body } = {}) {
  const options = { method };
  if (body !== undefined) {
    options.headers = { "Content-Type": "application/json" };
    options.body = typeof body === "string" ? body : JSON.stringify(body);
  }
  return fetch(path, options);
}

export async function fetchActivitySuggestion(name) {
  if (!name) return null;
  const response = await request("/api/suggest-activity", {
    method: "POST",
    body: { name }
  });
  if (!response.ok) throw new Error("suggest-activity failed: " + response.status);
  return (await response.json()).suggestion;
}
