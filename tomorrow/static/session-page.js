
import { request, state } from "./session-state.js";
import { fetchActivitySuggestion } from "./session-state.js";
import { clockLabel, endClock, fmtDur, toClock, toMin, toWakeMin } from "./clock.js";
import { buildRailRows, computeRowHeights, computeHourTicks } from "./rail.js";

const TIMING_FIELDS = ["start", "duration_minutes", "end"];
const SUGGESTIBLE_FIELDS = ["checklist", "checklist_items", ...TIMING_FIELDS];

function clockValue(input) {
  return String(input.value || "").slice(0, 5);
}

function checklistPayload(form) {
  const value = form.checklist ? form.checklist.value : "";
  return value || null;
}

function checklistItemsPayload(form) {
  const raw = form.checklist_items ? form.checklist_items.value : "";
  return raw.split("\n").map(line => line.trim()).filter(Boolean);
}

function markTouched(form, fieldNames) {
  fieldNames.forEach(fieldName => {
    if (form[fieldName]) form[fieldName].dataset.touched = "1";
  });
}

function isTouched(form, fieldName) {
  return Boolean(form[fieldName] && form[fieldName].dataset.touched === "1");
}

function untouchedField(form, fieldName) {
  return form[fieldName] && !isTouched(form, fieldName) ? form[fieldName] : null;
}

function autofill(form, fieldName, value) {
  const field = untouchedField(form, fieldName);
  if (!field) return;
  if (!("original" in field.dataset)) field.dataset.original = field.value;
  field.value = value;
}

function restoreAutofilled(form, fieldNames) {
  fieldNames.forEach(fieldName => {
    const field = untouchedField(form, fieldName);
    if (!field || !("original" in field.dataset)) return;
    field.value = field.dataset.original;
    delete field.dataset.original;
  });
}

// Unsaved input (user stories 14-17): form input the planner has not saved,
// kept in memory for as long as the page lives and keyed by what reopening
// its form needs -- an existing item by its id, an item that does not exist
// yet by the type of its form, a day bound by which end it is. Item ids are
// unique across kinds and survive a type conversion, so no conversion can
// orphan a record. Nothing here is sent to the server or survives a reload.

// Key the record of an item that already exists in the Session.
function unsavedItemKey(id) {
  return "item:" + id;
}

// Key the record of a form that would add a new item of this kind.
function unsavedNewKey(kind) {
  return "new:" + kind;
}

// Key the record of the wake or sleep day-bound form.
function unsavedBoundKey(which) {
  return "bounds:" + which;
}

// Read every named field of a form into a plain name-to-value object.
function formSnapshot(form) {
  const values = {};
  for (const field of form.elements) {
    if (!field.name) continue;
    values[field.name] = field.value;
  }
  return values;
}

// Compare two snapshots, counting a missing field as an empty one.
function snapshotsEqual(a, b) {
  const names = new Set([...Object.keys(a), ...Object.keys(b)]);
  for (const name of names) {
    if ((a[name] || "") !== (b[name] || "")) return false;
  }
  return true;
}

// Write a snapshot back into a form, telling the page each field changed.
function applySnapshot(form, values) {
  Object.keys(values).forEach(name => {
    const field = form.elements[name];
    if (!field) return;
    field.value = values[name];
    // The Name field alone triggers an Activity Template lookup on "input"
    // (suggestFromName), which can overwrite an unrelated field such as
    // Checklist once it resolves. Restoring a kept snapshot is not the user
    // retyping the name, so that lookup must not fire a second time here.
    if (name !== "name") field.dispatchEvent(new Event("input", { bubbles: true }));
    field.dispatchEvent(new Event("change", { bubbles: true }));
  });
}

// Record whichever form is open in #sheet (if any opted in with
// registerUnsavedForm) as unsaved if it differs from the values it opened
// with -- or clear a stale record if the user has typed their way back to
// those values.
function captureUnsavedFromOpenForm() {
  const form = document.querySelector("#sheet form[data-unsaved-key]");
  if (!form) return;
  const key = form.dataset.unsavedKey;
  const pristine = JSON.parse(form.dataset.unsavedPristine || "{}");
  const current = formSnapshot(form);
  if (snapshotsEqual(pristine, current)) delete state.unsaved[key];
  else state.unsaved[key] = current;
  refreshUnsavedMarks();
}

// Redraw the "unsaved" marks on the rail, tray, Drafts and To-dos. Closing a
// form never mutates Session data, so nothing else would trigger the
// re-render a change to state.unsaved needs.
function refreshUnsavedMarks() {
  if (!state.current) return;
  renderRail(state.current);
  renderTray(state.current);
  renderDrafts(state.current);
  renderTodos(state.current);
}

// Take over a form once it has rendered its default or original values:
// restore a kept snapshot over them (marking restored fields touched, so
// autofill never overwrites what the user typed), and record the pristine
// snapshot that detects a real change when this form next closes.
function registerUnsavedForm(form, key) {
  form.dataset.unsavedKey = key;
  form.dataset.unsavedPristine = JSON.stringify(formSnapshot(form));
  const saved = state.unsaved[key];
  if (!saved) return;
  applySnapshot(form, saved);
  Object.keys(saved).forEach(name => {
    if (form.elements[name]) form.elements[name].dataset.touched = "1";
  });
  const banner = document.createElement("div");
  banner.className = "unsaved-banner";
  banner.innerHTML = '<span>Unsaved changes</span>' +
    '<button type="button" class="ghost" data-discard-unsaved>Discard</button>';
  form.insertBefore(banner, form.firstChild);
}

// Throw away a form's kept input and put the values it opened with back.
function discardUnsavedForm(form) {
  const key = form.dataset.unsavedKey;
  if (key) delete state.unsaved[key];
  const pristine = JSON.parse(form.dataset.unsavedPristine || "{}");
  applySnapshot(form, pristine);
  Object.keys(pristine).forEach(name => {
    if (form.elements[name]) delete form.elements[name].dataset.touched;
  });
  removeUnsavedBanner(form);
  refreshUnsavedMarks();
}

// Drop the "Unsaved changes" note, which a form keeps only while a record of
// its own is waiting to be saved or discarded.
function removeUnsavedBanner(form) {
  const banner = form.querySelector(".unsaved-banner");
  if (banner) banner.remove();
}

// Forget one record, and let a form still showing those values know they
// count as saved, so closing it does not record them as unsaved again.
function clearUnsavedRecord(key) {
  delete state.unsaved[key];
  const form = document.querySelector("#sheet form[data-unsaved-key]");
  if (!form || form.dataset.unsavedKey !== key) return;
  form.dataset.unsavedPristine = JSON.stringify(formSnapshot(form));
  removeUnsavedBanner(form);
}

// Report whether an item in the Session has input waiting to be saved.
function hasUnsavedItem(id) {
  return Boolean(state.unsaved[unsavedItemKey(id)]);
}

// The mark an item carries wherever it is drawn while its input is unsaved.
function unsavedTagHtml() {
  return '<span class="unsaved-tag">✎ Unsaved</span>';
}

// Forget the records of items this Session no longer holds: an item removed
// by Undo, Redo, Reset or Drop never keeps its unsaved input. Keys for items
// that do not exist yet are left alone -- they belong to an add form, and
// are cleared on that form's own successful add instead.
function pruneUnsavedForMissingItems(session) {
  const liveIds = new Set([
    ...(session.anchors || []).map(item => item.id),
    ...(session.flexes || []).map(item => item.id),
    ...(session.drafts || []).map(item => item.id),
    ...(session.todos || []).map(item => item.id)
  ]);
  Object.keys(state.unsaved).forEach(key => {
    if (key.startsWith("item:") && !liveIds.has(key.slice("item:".length))) {
      delete state.unsaved[key];
    }
  });
}

// Open the form a kept-unsaved key names, so that Submit can send the
// planner to it (user story 17). Reports false when there is no such form
// left to open, so that an unreachable record cannot block Submit for good.
function openUnsavedForm(key) {
  const separator = key.indexOf(":");
  const route = key.slice(0, separator);
  const value = key.slice(separator + 1);
  if (route === "bounds") {
    sheetEditBound(value);
    return true;
  }
  if (route === "new") {
    const addForms = {
      anchor: sheetAddAnchor,
      flex: sheetAddFlex,
      draft: sheetAddDraft,
      todo: sheetAddTodo
    };
    if (!addForms[value]) return false;
    addForms[value]();
    return true;
  }
  const itemForms = [
    [findAnchor, sheetEditAnchor],
    [findFlex, sheetEditFlex],
    [findDraft, sheetPromote],
    [findTodo, sheetEditTodo]
  ];
  for (const [find, openForm] of itemForms) {
    const item = find(value);
    if (item) {
      openForm(item);
      return true;
    }
  }
  return false;
}


    function markTemplateDirty() {
      if (!state.templateMode) return;
      state.templateDirty = true;
      document.getElementById("template-saved").textContent = "Unsaved changes";
    }

    function cloneTemplate(value) {
      return JSON.parse(JSON.stringify(value));
    }

    window.addEventListener("beforeunload", event => {
      if (!state.templateMode || !state.templateDirty) return;
      event.preventDefault();
      event.returnValue = "You have unsaved template changes.";
      return event.returnValue;
    });

    document.getElementById("template-editor").addEventListener("input", markTemplateDirty);
    document.getElementById("template-reset").addEventListener("click", () => {
      if (!state.templateMode || !state.templateInitial) return;
      if (state.templateDirty && !window.confirm("Discard unsaved template changes?")) return;
      const source = state.templateInitial.template;
      state.templateDraft = cloneTemplate(state.templateInitial.draft);
      state.templateArmedFlex = null;
      const form = document.getElementById("template-editor");
      form.elements.name.value = source.name || "";
      form.elements.weekday.value = source.weekday || "";
      state.templateDirty = false;
      document.getElementById("template-saved").textContent = "Reset";
      renderTemplateEntries();
    });
    document.getElementById("template-back").addEventListener("click", () => {
      window.location.href = "/library";
    });

    function esc(value) {
      return String(value).replace(/[&<>"']/g, ch => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
      }[ch]));
    }

    function checklistName(checklistId) {
      if (!checklistId || !state.current) return "";
      const entry = (state.current.checklists || []).find(item => item.id === checklistId);
      return entry ? entry.name : "";
    }

    function checklistRows(checklistId) {
      const entries = state.current ? state.current.checklists : (state.templateDraft && state.templateDraft.checklists) || [];
      if (!checklistId) return [];
      const entry = entries.find(item => item.id === checklistId);
      return entry ? (entry.items || []) : [];
    }

    function checklistField(selectedId, selectedItems, oneTimeRowsAllowed) {
      const allowRows = oneTimeRowsAllowed !== false;
      const selected = selectedId || "";
      // A reference item carries no `checklist_items` of its own; its rows
      // editor is prefilled from the referenced Checklist's current rows so
      // the first edit has something concrete to detach away from.
      const rows = (selectedItems && selectedItems.length
        ? selectedItems
        : checklistRows(selected)
      ).join("\n");
      const entries = state.current ? state.current.checklists : (state.templateDraft && state.templateDraft.checklists) || [];
      const options = entries.map(entry =>
        '<option value="' + esc(entry.id) + '"' +
        (entry.id === selected ? " selected" : "") + ">" +
        esc(entry.name) + "</option>"
      ).join("");
      const select = '<label>Checklist <select name="checklist" data-checklist-select="1"' +
        (selected || rows ? ' data-touched="1"' : "") + ">" +
        '<option value="">None</option>' + options + "</select></label>";
      if (!allowRows) return select;
      // Reusable objects (Day Template entries) never carry one-time rows.
      return select +
        '<label>One-time rows (one per line)<textarea name="checklist_items"' +
        (rows ? ' data-touched="1"' : "") + '>' + esc(rows) + "</textarea></label>";
    }

    // Activity Template autocomplete: a matching Activity Template pre-fills its
    // start/duration and Checklist; otherwise a bare Checklist name match fills
    // only the Checklist. Touched fields are never overridden.
    function applyActivitySuggestion(form, suggestion) {
      const checklist = untouchedField(form, "checklist");
      if (!suggestion || suggestion.kind !== "activity") {
        restoreAutofilled(form, TIMING_FIELDS);
        if (checklist) checklist.value = (suggestion && suggestion.checklist_id) || "";
        return;
      }
      if (checklist) checklist.value = suggestion.checklist || "";
      const endMode = form.dataset.durationMode === "end";
      if (suggestion.start && !(endMode && isTouched(form, "end"))) {
        autofill(form, "start", suggestion.start);
      }
      autofill(form, "duration_minutes", suggestion.duration_minutes);
      if (endMode && form.start && form.start.value) {
        autofill(form, "end", endClock(clockValue(form.start), suggestion.duration_minutes));
      }
    }

    async function suggestFromName(form) {
      if (!form || !form.name) return;
      const request = ++state.latestSuggestRequest;
      let suggestion;
      try {
        suggestion = await fetchActivitySuggestion(form.name.value.trim());
      } catch (error) {
        console.error(error);
        return;
      }
      if (request !== state.latestSuggestRequest || !form.isConnected) return;
      if (suggestion) {
        if (suggestion.duration_minutes) form.dataset.suggestedDuration = suggestion.duration_minutes;
        if (suggestion.start) form.dataset.suggestedStart = suggestion.start;
      }
      applyActivitySuggestion(form, suggestion);
    }

    // The rail's available height is whatever the centre column leaves once
    // its other children (the heading, + Anchor, wake/sleep caps, the
    // Day Template editor/offer when shown) take their share. Below 1080px
    // the centre column has no fixed height of its own -- it grows with the
    // page, which would make this circular -- so there a fixed budget
    // stands in, as in the #175 prototype's own narrow-window fallback.
    const RAIL_NARROW_HEIGHT_PX = 640;
    // An element's height with its own margins, which the rail cannot use.
    function outerHeightPx(el) {
      const style = getComputedStyle(el);
      return el.offsetHeight + parseFloat(style.marginTop || 0) + parseFloat(style.marginBottom || 0);
    }
    // Pixels the rail can share out, measured from the centre column.
    function railAvailableHeightPx() {
      if (window.innerWidth < 1080) return RAIL_NARROW_HEIGHT_PX;
      const area = document.querySelector(".area-centre");
      const rail = document.getElementById("rail");
      if (!area || !rail) return RAIL_NARROW_HEIGHT_PX;
      let used = 0;
      for (const child of area.children) {
        // A hidden sibling (the Day Template editor and offer, most of the
        // time) still has margins, and they take no space from the rail.
        if (child !== rail && child.offsetHeight > 0) used += outerHeightPx(child);
      }
      // The rail's own margin takes space from the same budget too.
      const railStyle = getComputedStyle(rail);
      used += parseFloat(railStyle.marginTop || 0) + parseFloat(railStyle.marginBottom || 0);
      return Math.max(0, area.clientHeight - used);
    }

    // Short rail labels for each conflict kind session_view reports (see
    // tomorrow/session.py's `_rail_conflicts`); the full sentence from
    // `message` is kept too, as a tooltip, so the mark is explained in
    // words as well as color without crowding the block.
    const CONFLICT_LABELS = {
      anchor_overlap: "Overlap",
      anchor_out_of_bounds: "Outside day bounds",
      flex_does_not_fit: "Doesn't fit"
    };

    function conflictsByItemId(session) {
      const map = {};
      (session.conflicts || []).forEach(entry => {
        (entry.item_ids || []).forEach(id => {
          (map[id] = map[id] || []).push(entry);
        });
      });
      return map;
    }

    // Row-building itself (gaps, overlap clustering into lanes, sizing) is
    // the pure rail.js module (issue #185); this just shapes the Session's
    // Anchors/Flex into the flat occupied-item list that module expects.
    function railRows(session) {
      const conflicts = conflictsByItemId(session);
      const tagConflicts = item => {
        item.conflicts = conflicts[item.id] || [];
        return item;
      };
      const occupied = (session.anchors || []).map(item => tagConflicts({
        kind: "anchor",
        id: item.id,
        name: item.name,
        start: item.start,
        durationMin: item.duration_minutes,
        end: endClock(item.start, item.duration_minutes),
        checklist: item.checklist,
        source: item.source
      })).concat((session.flexes || []).filter(item => item.start).map(item => tagConflicts({
        kind: "flex",
        id: item.id,
        name: item.name,
        start: item.start,
        durationMin: item.duration_minutes,
        end: endClock(item.start, item.duration_minutes),
        checklist: item.checklist,
        source: item.source
      })));
      return buildRailRows(occupied, session.bounds);
    }

    function sessionUndoBlocked() {
      return state.sheetKind === "edit";
    }

    // Brings a blocker's item into view and into focus, wherever it is drawn:
    // the rail, the unplaced-Flex tray and the Drafts list all tag the item
    // with `data-blocker-item`, so an open form's `data-id` cannot shadow it.
    function focusBlockedItem(itemId) {
      const el = document.querySelector('[data-blocker-item="' + CSS.escape(itemId) + '"]');
      if (!el) return;
      el.scrollIntoView({ block: "center" });
      el.focus();
    }

    // One entry of the list: a button that goes to its item, or plain text
    // for a page-level problem (no item_ids) with nothing to go to.
    function blockerEntryHtml(entry) {
      const itemId = (entry.item_ids || [])[0];
      const body = esc(entry.message);
      if (!itemId) return '<li><span class="blocker-entry">' + body + "</span></li>";
      return '<li><button type="button" class="blocker-entry" data-focus-item="' +
        esc(itemId) + '">' + body + "</button></li>";
    }

    // The lasting list shown under Submit (user stories 22-25, 29): nothing
    // before the first Submit attempt, titled with the number left, each
    // entry linking to its item, and gone once nothing is left.
    function renderBlockers(session) {
      const entries = isBlocked(session) ? session.blocker_entries : [];
      document.getElementById("blockers").hidden = !entries.length;
      document.getElementById("blockers-list").innerHTML = entries.map(blockerEntryHtml).join("");
      if (!entries.length) return;
      document.getElementById("blockers-title").textContent =
        entries.length === 1 ? "1 thing left to resolve" : entries.length + " things left to resolve";
    }

    // Whether the page is in its post-Submit state: Submit was pressed and
    // something still blocks it, so conflicts show red rather than amber.
    function isBlocked(session) {
      return state.submitAttempted && (session.blocker_entries || []).length > 0;
    }

    const TOAST_TIMEOUT_MS = 3000;
    let toastTimer = null;

    function hideToast() {
      if (toastTimer) {
        clearTimeout(toastTimer);
        toastTimer = null;
      }
      const el = document.getElementById("toast");
      if (el) {
        el.hidden = true;
        const messageEl = el.querySelector(".toast-message");
        if (messageEl) messageEl.textContent = "";
        else el.textContent = "";
        const actionEl = el.querySelector(".toast-action");
        if (actionEl) {
          actionEl.hidden = true;
          actionEl.textContent = "";
          actionEl.onclick = null;
        }
      }
    }

    // Says something to a screen reader that the page shows no other way.
    function announce(message) {
      const el = document.getElementById("announcer");
      if (!el) return;
      el.textContent = message;
    }

    function getToastEl() {
      let el = document.getElementById("toast");
      if (!el) {
        el = document.createElement("div");
        el.id = "toast";
        el.className = "toast";
        el.setAttribute("role", "status");
        el.setAttribute("aria-live", "polite");
        el.hidden = true;
        el.innerHTML = '<span class="toast-message"></span><button type="button" class="toast-action" hidden></button>';
        el.addEventListener("click", hideToast);
        document.body.appendChild(el);
      }
      return el;
    }

    function showToast(message, action = null, timeoutMs = TOAST_TIMEOUT_MS) {
      hideToast();
      const el = getToastEl();
      const messageEl = el.querySelector(".toast-message");
      if (messageEl) messageEl.textContent = message;
      else el.textContent = message;
      const actionEl = el.querySelector(".toast-action");
      if (actionEl) {
        if (action) {
          actionEl.textContent = action.label;
          actionEl.hidden = false;
          actionEl.onclick = event => {
            event.stopPropagation();
            hideToast();
            action.onClick();
          };
        } else {
          actionEl.hidden = true;
          actionEl.textContent = "";
          actionEl.onclick = null;
        }
      }
      el.hidden = false;
      toastTimer = setTimeout(hideToast, timeoutMs);
    }

    const UNDO_TOAST_TIMEOUT_MS = 6000;

    function showUndoToast(message) {
      showToast(message, { label: "Undo", onClick: () => mutate("/api/undo", {}) }, UNDO_TOAST_TIMEOUT_MS);
    }

    function showDropToast(item, fallbackName) {
      showUndoToast(`Dropped “${item ? item.name : fallbackName}”`);
    }

    function setChromeEnabled() {
      if (!state.current) return;
      const blocked = sessionUndoBlocked();
      document.getElementById("undo").disabled = blocked || !state.current.can_undo;
      document.getElementById("redo").disabled = blocked || !state.current.can_redo;
    }

    let pendingRetry = null;
    let sessionClosed = false;
    let libraryPickerOpener = null;

    function hideServerDown() {
      pendingRetry = null;
      const el = document.getElementById("server-down");
      if (el) el.hidden = true;
    }

    function showServerDown(retry) {
      pendingRetry = retry;
      const el = document.getElementById("server-down");
      if (el) el.hidden = false;
    }

    // The one path every request goes through for a network failure: shows the
    // lasting "server isn't running" message with `retry` wired to Retry, and
    // returns null instead of a response so the caller's input is left intact.
    async function fetchOrServerDown(path, options, retry) {
      let response;
      try {
        response = await request(path, options);
      } catch (networkError) {
        showServerDown(retry);
        return null;
      }
      hideServerDown();
      return response;
    }

    function enterClosingState() {
      sessionClosed = true;
      hideServerDown();
      const message = document.getElementById("closing-state-message");
      if (message) {
        const label = (state.current && state.current.plan_date_label) || "tomorrow";
        message.textContent = `The Plan for ${label} is written.`;
      }
      const el = document.getElementById("closing-state");
      if (el) el.hidden = false;
    }

    // Inline style for a block: a lone item takes its whole row, an item
    // sharing a row is placed absolutely in its own column at its own
    // time-proportional top and height (issue #185, story 4).
    function blockStyle(heightPx, posStyle) {
      if (!posStyle) return "min-height:" + heightPx + "px";
      return "position:absolute;top:" + posStyle.top + "px;left:" + posStyle.leftPct +
        "%;width:calc(" + posStyle.widthPct + "% - 0.3rem);height:" + heightPx + "px";
    }

    // Lays out one cluster row's items, drawing each with `renderItem(item,
    // heightPx, posStyle)`: a lone item fills the row, items that overlap
    // share it side by side, each sized and placed by its own time.
    function renderClusterRow(row, heightPx, renderItem) {
      if (row.items.length <= 1) return renderItem(row.items[0], heightPx, null);
      const widthPct = 100 / row.items.length;
      return '<div class="cluster-row" style="min-height:' + heightPx + 'px">' +
        row.items.map((item, columnIndex) => renderItem(
          item,
          heightPx * item.durationMin / row.durationMin,
          {
            top: heightPx * (item.startMin - row.startMin) / row.durationMin,
            leftPct: columnIndex * widthPct,
            widthPct: widthPct
          }
        )).join("") +
        "</div>";
    }

    // Renders one occupied item's block, conflict marks and all.
    function renderBlock(item, wakeClock, blocked, heightPx, posStyle) {
      const startLabel = clockLabel(item.start, wakeClock);
      const endLabel = item.end ? clockLabel(item.end, wakeClock) : item.end;
      const checklistLabel = checklistName(item.checklist);
      const icloudTag = item.source === "icloud" ? '<span class="icloud-tag">📅 iCloud</span>' : "";
      const dailyTag = item.source === "daily" ? '<span class="daily-tag">🔁 daily</span>' : "";
      const conflicts = item.conflicts || [];
      const conflictClass = conflicts.length ? " conflict" + (blocked ? " blocked" : "") : "";
      const beyondClass = item.beyond ? " beyond-rail" : "";
      const unsaved = hasUnsavedItem(item.id);
      const unsavedClass = unsaved ? " has-unsaved" : "";
      const unsavedTag = unsaved ? unsavedTagHtml() : "";
      const conflictLabel = conflicts.length
        ? '<div class="conflict-label' + (blocked ? " blocked" : "") + '" title="' +
          esc(conflicts.map(entry => entry.message).join(" ")) + '">⚠ ' +
          esc(conflicts.map(entry => CONFLICT_LABELS[entry.kind] || "Conflict").join(", ")) +
          "</div>"
        : "";
      const style = blockStyle(heightPx, posStyle);
      return '<button type="button" class="block ' + item.kind + conflictClass + beyondClass + unsavedClass +
        '" data-kind="' + item.kind + '" data-id="' + esc(item.id) +
        '" data-blocker-item="' + esc(item.id) + '" style="' + style + '">' +
        '<div class="block-title">' + esc(item.name) + icloudTag + dailyTag + unsavedTag + "</div>" +
        (checklistLabel ? '<div class="block-checklist">' + esc(checklistLabel) + "</div>" : "") +
        conflictLabel +
        '<div class="block-range">' + esc(startLabel) + "–" + esc(endLabel) +
        " · " + esc(fmtDur(item.durationMin)) + "</div></button>";
    }

    // One tick per hour in the gutter, instead of a time label on every row
    // (issue #185, story 33): the only place a time is drawn, so it can
    // never cross the rail line, and it matches each row's real position.
    function renderHourTicks(rows, heights, bounds) {
      return computeHourTicks(rows, heights, bounds).map(tick =>
        '<span class="rail-tick" style="top:' + tick.offsetPx + 'px">' + esc(tick.clock) + "</span>"
      ).join("");
    }

    // Name and duration of the armed Flex in Session mode, or null when
    // nothing is armed.
    function armedFlexInfo() {
      if (!state.armedFlexId || !state.current) return null;
      const item = findFlex(state.armedFlexId);
      if (!item) return null;
      const duration = Number(item.duration_minutes != null ? item.duration_minutes : item.duration) || 0;
      return { name: item.name, duration: duration };
    }

    // The armed Flex of whichever mode is showing, or null.
    function currentArmedFlexInfo() {
      return state.templateMode ? templateArmedFlexInfo() : armedFlexInfo();
    }

    // Names the armed Flex above the rail, so that arming is visible
    // (issue #190, story 50).
    function renderArmedBar() {
      const info = currentArmedFlexInfo();
      document.getElementById("armed-bar-label").textContent = info ? "Placing " + info.name : "";
      document.getElementById("armed-bar").hidden = !info;
    }

    // One Gap row of the rail. With a Flex armed, a Gap it fits is
    // highlighted and one too short for it is disabled with the reason
    // (issue #190, stories 10 and 50). `kindAttrs` marks the Gap as the
    // Session rail's or the Day Template rail's; the click and keydown
    // handlers select on it.
    function renderGapRow(row, heightPx, armedInfo, kindAttrs) {
      let className = "gap";
      let cta = "Place Flex";
      let disabledAttrs = "";
      if (armedInfo && armedInfo.duration > row.durationMin) {
        className += " disabled";
        cta = "Too short";
        disabledAttrs = ' disabled aria-disabled="true" title="' + esc(
          armedInfo.name + " (" + fmtDur(armedInfo.duration) +
          ") does not fit in this gap (" + fmtDur(row.durationMin) + ")"
        ) + '"';
      } else if (armedInfo) {
        className += " armed";
        cta = "Place here";
      }
      return '<button type="button" class="' + className + '" ' + kindAttrs + ' data-start="' +
        esc(row.start) + '" data-end="' + esc(row.end) + '" data-duration="' + row.durationMin +
        '" style="min-height:' + heightPx + 'px"' + disabledAttrs + '>' +
        "<span>Gap · " + esc(fmtDur(row.durationMin)) + "</span>" +
        '<span class="cta">' + cta + "</span></button>";
    }

    // Shared by the armed bar's Cancel button and Esc (user story 57): Esc
    // closes the innermost thing open, so an armed Flex is only disarmed
    // once no dialog and no form are open.
    function disarmFlex() {
      if (state.templateMode) {
        state.templateArmedFlex = null;
        if (state.templateDraft) renderTemplateEntries();
      } else {
        state.armedFlexId = null;
        if (state.current) render(state.current);
      }
    }

    // Whether a Flex is armed for placement in whichever mode is showing.
    function isFlexArmed() {
      return state.templateMode ? !!state.templateArmedFlex : !!state.armedFlexId;
    }

    document.getElementById("armed-bar-cancel").addEventListener("click", disarmFlex);

    function renderRail(session) {
      clearGapHover();
      const blocked = isBlocked(session);
      const wakeClock = session.bounds.wake;
      const rows = railRows(session);
      const heights = computeRowHeights(rows, railAvailableHeightPx());
      const armedInfo = armedFlexInfo();
      const rowsHtml = rows.map((row, index) => {
        const h = heights[index];
        if (row.kind === "gap") {
          return renderGapRow(row, h, armedInfo, 'data-kind="gap"');
        }
        if (row.kind === "cluster") {
          return renderClusterRow(row, h, (item, itemHeight, posStyle) =>
            renderBlock(item, wakeClock, blocked, itemHeight, posStyle));
        }
        // A beyond-day-bounds Anchor, drawn past the rail's end.
        return renderBlock(row, wakeClock, blocked, h, null);
      }).join("");
      document.getElementById("rail").innerHTML = rowsHtml + renderHourTicks(rows, heights, session.bounds);
    }

    function renderTray(session) {
      const unplaced = (session.flexes || []).filter(item => !item.start);
      const blocked = isBlocked(session);
      const tray = document.getElementById("tray");
      if (!unplaced.length) {
        tray.classList.add("empty");
        tray.innerHTML = "No unplaced Flex.";
        return;
      }
      tray.classList.remove("empty");
      tray.innerHTML =
        '<p class="tray-hint">Place / Change Duration / Drop any time</p>' +
        '<div class="tray-chips">' + unplaced.map(item =>
          '<div class="flex-chip' + (state.armedFlexId === item.id ? " armed" : "") +
          (blocked ? " blocked" : "") +
          (hasUnsavedItem(item.id) ? " has-unsaved" : "") +
          '" tabindex="-1" data-arm="' + esc(item.id) +
          '" data-blocker-item="' + esc(item.id) + '">' +
          '<span class="name">' + esc(item.name) +
          (item.source === "daily" ? '<span class="daily-tag">🔁 daily</span>' : "") +
          (hasUnsavedItem(item.id) ? unsavedTagHtml() : "") + "</span>" +
          '<span class="meta">' + esc(fmtDur(item.duration_minutes)) + " · unplaced</span>" +
          '<div class="ops">' +
          '<button type="button" data-edit-flex="' + esc(item.id) + '" aria-label="Edit ' + esc(item.name) + '">Edit</button>' +
          '<button type="button" data-place="' + esc(item.id) + '" aria-label="Place ' + esc(item.name) + '">Place</button>' +
          '<button type="button" data-drop="' + esc(item.id) + '" aria-label="Drop ' + esc(item.name) + '">Drop</button>' +
          "</div></div>"
        ).join("") + "</div>";
    }

    function renderDrafts(session) {
      const drafts = session.drafts || [];
      const blocked = isBlocked(session);
      const list = document.getElementById("drafts");
      if (!drafts.length) {
        list.classList.add("empty");
        list.innerHTML = "";
        return;
      }
      list.classList.remove("empty");
      list.innerHTML =
        drafts.map(item =>
          '<div class="draft-chip' + (blocked ? " blocked" : "") +
          (hasUnsavedItem(item.id) ? " has-unsaved" : "") +
          '" tabindex="-1" data-blocker-item="' +
          esc(item.id) + '">' +
          '<div class="row"><span>' + esc(item.name) +
          (item.source === "icloud" ? ' <span class="icloud-tag">📅 iCloud</span>' : "") +
          (item.overdue ? ' <span class="overdue-tag">Overdue</span>' : "") +
          (hasUnsavedItem(item.id) ? unsavedTagHtml() : "") +
          "</span>" +
          '<button type="button" data-promote="' + esc(item.id) + '" aria-label="Edit ' + esc(item.name) + '">Edit</button>' +
          '<button type="button" data-drop-draft="' + esc(item.id) + '" aria-label="Drop ' + esc(item.name) + '">Drop</button>' +
          "</div>" +
          (item.note ? '<div class="draft-note">' + esc(item.note) + "</div>" : "") +
          "</div>"
        ).join("");
    }

    function renderTodos(session) {
      const todos = session.todos || [];
      const tray = document.getElementById("todos-tray");
      if (!todos.length) {
        tray.classList.add("empty");
        tray.innerHTML = "No To-dos.";
        return;
      }
      tray.classList.remove("empty");
      tray.innerHTML =
        '<p class="tray-hint">Sometime tomorrow, no time needed</p>' +
        '<div class="tray-chips">' + todos.map(item =>
          '<div class="todo-chip' + (hasUnsavedItem(item.id) ? " has-unsaved" : "") +
          '" data-edit-todo="' + esc(item.id) + '">' +
          '<span class="name">' + esc(item.name) +
          (hasUnsavedItem(item.id) ? unsavedTagHtml() : "") + "</span>" +
          (item.note ? '<div class="note">' + esc(item.note) + "</div>" : "") +
          '<div class="ops">' +
          '<button type="button" data-edit-todo="' + esc(item.id) + '" aria-label="Edit ' + esc(item.name) + '">Edit</button>' +
          '<button type="button" data-drop-todo="' + esc(item.id) + '" aria-label="Drop ' + esc(item.name) + '">Drop</button>' +
          "</div></div>"
        ).join("") + "</div>";
    }

    // The rail, tray, Drafts and To-dos are fully re-rendered on every
    // change, which would otherwise drop keyboard focus and scroll position
    // (user story 56, acceptance: re-rendering keeps focus and scroll
    // position). A focused row is identified by its stable data attributes,
    // since ids are not always present (a Gap has no id, only a start).
    const RERENDER_SCROLL_CONTAINERS = [
      ".area-flexcol", ".area-draftscol", ".drafts", ".area-centre", ".area-todos", ".tray-chips"
    ];
    const RERENDER_FOCUS_ATTRS = [
      "data-id", "data-start", "data-end", "data-arm", "data-edit-flex", "data-place",
      "data-drop", "data-promote", "data-drop-draft", "data-edit-todo", "data-drop-todo",
      "data-blocker-item", "data-template-action", "data-source", "data-index", "data-kind"
    ];

    // A selector that finds `el` again after its subtree is replaced, or null
    // when nothing about it is stable enough to match on.
    function describeFocusable(el) {
      if (!el || el === document.body || el === document.documentElement) return null;
      if (el.id) return "#" + CSS.escape(el.id);
      const parts = [];
      for (const attr of RERENDER_FOCUS_ATTRS) {
        if (el.hasAttribute(attr)) parts.push("[" + attr + '="' + CSS.escape(el.getAttribute(attr)) + '"]');
      }
      if (!parts.length) return null;
      return el.tagName.toLowerCase() + parts.join("");
    }

    // The focused row and every scrollable column's offset, before a render.
    function captureRerenderFocus() {
      const descriptor = describeFocusable(document.activeElement);
      const scroll = RERENDER_SCROLL_CONTAINERS.map(sel => {
        const el = document.querySelector(sel);
        return el ? [sel, el.scrollTop] : null;
      }).filter(Boolean);
      return { descriptor, scroll };
    }

    // Puts back what captureRerenderFocus took, on the freshly rendered nodes.
    function restoreRerenderFocus(captured) {
      const applyScroll = () => {
        for (const [sel, top] of captured.scroll) {
          const el = document.querySelector(sel);
          if (el) el.scrollTop = top;
        }
      };
      applyScroll();
      if (captured.descriptor) {
        const el = document.querySelector(captured.descriptor);
        // preventScroll, because the point is to put focus back exactly
        // where the scroll position above already left it, not to let the
        // browser's default focus-follows-scroll pull the column again.
        if (el) el.focus({ preventScroll: true });
      }
      applyScroll();
    }

    function render(session) {
      const focusCapture = captureRerenderFocus();
      state.current = session;
      pruneUnsavedForMissingItems(session);
      if (state.armedFlexId) {
        const stillUnplaced = (session.flexes || []).some(
          item => item.id === state.armedFlexId && !item.start
        );
        if (!stillUnplaced) state.armedFlexId = null;
      }
      // Nothing left to resolve: the page returns to its pre-Submit state, so
      // a later conflict is amber again until Submit is pressed once more.
      if (!(session.blocker_entries || []).length) state.submitAttempted = false;
      document.title = session.plan_date_label;
      document.getElementById("plan-date").textContent = session.plan_date_label;
      const weatherEl = document.getElementById("weather");
      const hourlyStrip = document.getElementById("weather-hourly-strip");
      if (session.weather && session.weather.summary) {
        // Status icons are plain text or single-color (issue #194): the page
        // builds its own plain-text summary instead of the Plan's emoji one.
        const plainSummary = [
          session.weather.location_name,
          `${session.weather.low_c}\u00b0 / ${session.weather.high_c}\u00b0`,
          session.weather.condition
        ].filter(Boolean).join(" · ");
        const hasHourly = Array.isArray(session.weather.hourly) && session.weather.hourly.length > 0;
        if (hasHourly) {
          // The control's state always comes from whether the strip is open
          // (issue #194), so a re-render must read, not reset, that state.
          const wasOpen = hourlyStrip ? !hourlyStrip.hidden : false;
          weatherEl.innerHTML = `<button type="button" class="weather-pill" id="weather-toggle" aria-expanded="${wasOpen}" aria-controls="weather-hourly-strip"><span class="weather-summary">${esc(plainSummary)}</span> <span class="weather-indicator" aria-hidden="true">${wasOpen ? "▴" : "▾"}</span></button>`;
          if (hourlyStrip) {
            hourlyStrip.innerHTML = `<div class="weather-cards-scroll">` +
              session.weather.hourly.map(card => `
                <div class="weather-card">
                  <span class="card-hour">${esc(card.hour)}</span>
                  <span class="card-condition">${esc(card.condition)}</span>
                  <span class="card-temp">${card.temperature_c}°</span>
                  ${card.precipitation_probability > 0 ? `<span class="card-precip">${card.precipitation_probability}%</span>` : ""}
                </div>
              `).join("") +
            `</div>`;
            hourlyStrip.hidden = !wasOpen;
            const toggle = document.getElementById("weather-toggle");
            toggle.onclick = () => {
              const expanded = toggle.getAttribute("aria-expanded") === "true";
              toggle.setAttribute("aria-expanded", String(!expanded));
              hourlyStrip.hidden = expanded;
              const ind = toggle.querySelector(".weather-indicator");
              if (ind) ind.textContent = expanded ? "▾" : "▴";
            };
          }
        } else {
          weatherEl.innerHTML = `<span class="weather-summary">${esc(plainSummary)}</span>`;
          if (hourlyStrip) {
            hourlyStrip.hidden = true;
            hourlyStrip.innerHTML = "";
          }
        }
      } else {
        if (hourlyStrip) {
          hourlyStrip.hidden = true;
          hourlyStrip.innerHTML = "";
        }
        const weatherBits = [];
        if (session.weather_name) {
          weatherBits.push('<span class="name">' + esc(session.weather_name) + "</span>");
        }
        if (session.weather_one_liner) weatherBits.push(esc(session.weather_one_liner));
        weatherEl.innerHTML = weatherBits.join(" · ");
      }
      document.getElementById("wake-cap").textContent = "↑ " + session.bounds.wake + " wake";
      document.getElementById("sleep-cap").textContent =
        clockLabel(session.bounds.sleep, session.bounds.wake) + " sleep ↓";
      renderTemplateOffer(session);
      renderArmedBar();
      renderRail(session);
      renderDrafts(session);
      renderTray(session);
      renderTodos(session);
      renderBlockers(session);
      setChromeEnabled();
      restoreRerenderFocus(focusCapture);
    }

    function renderTemplateOffer(session) {
      document.getElementById("template-offer").hidden = !session.show_template_offer;
    }

    function libraryRow(label, meta, buttonLabel, { disabled = false, title = "" } = {}) {
      const row = document.createElement("div");
      row.className = "library-row";
      const text = document.createElement("span");
      const labelEl = document.createElement("span");
      labelEl.className = "library-row-label";
      labelEl.textContent = label;
      text.appendChild(labelEl);
      if (meta) {
        const metaEl = document.createElement("span");
        metaEl.className = "library-row-meta";
        metaEl.textContent = meta;
        text.appendChild(metaEl);
      }
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = buttonLabel;
      button.disabled = disabled;
      if (title) button.title = title;
      row.appendChild(text);
      row.appendChild(button);
      return { row, button };
    }

    async function performLibraryAction(path, payload, errorEl) {
      const result = await mutate(path, payload, {
        onError: data => {
          errorEl.textContent = data.error || "Something went wrong.";
          errorEl.hidden = false;
        }
      });
      if (result) closeLibraryPicker();
    }

    async function renderLibraryPicker() {
      const errorEl = document.getElementById("library-picker-error");
      errorEl.hidden = true;
      const activityList = document.getElementById("library-activity-list");
      const dayList = document.getElementById("library-day-list");
      activityList.innerHTML = "";
      dayList.innerHTML = "";
      const response = await fetchOrServerDown("/api/library", { method: "GET" }, renderLibraryPicker);
      if (!response) return;
      const data = await response.json();

      if (!data.activity_templates.length) {
        activityList.innerHTML = '<p class="library-empty">No Activity Templates yet.</p>';
      }
      data.activity_templates.forEach(activity => {
        const meta = activity.start
          ? ("Anchor · " + activity.start)
          : ("Flex" + (activity.duration_minutes ? (" · " + activity.duration_minutes + " min") : ""));
        const { row, button } = libraryRow(activity.name, meta, "Add");
        button.addEventListener("click", () => {
          performLibraryAction("/api/activity-template/insert", { activity_id: activity.id }, errorEl);
        });
        activityList.appendChild(row);
      });

      const reasonEl = document.getElementById("library-day-reason");
      const blockedByOwnItems = Boolean(state.current && state.current.session_has_items);
      reasonEl.hidden = !blockedByOwnItems;
      reasonEl.textContent = blockedByOwnItems
        ? "Day Templates are disabled because you've already added items to tonight's Session."
        : "";
      if (!data.day_templates.length) {
        dayList.innerHTML = '<p class="library-empty">No Day Templates yet.</p>';
      }
      data.day_templates.forEach(template => {
        const { row, button } = libraryRow(
          template.name,
          template.weekday || "",
          "Apply",
          { disabled: blockedByOwnItems, title: blockedByOwnItems ? reasonEl.textContent : "" }
        );
        button.addEventListener("click", () => {
          performLibraryAction("/api/template", { action: "apply_named", template_id: template.id }, errorEl);
        });
        dayList.appendChild(row);
      });
    }

    function openLibraryPicker() {
      libraryPickerOpener = document.activeElement;
      const dialog = document.getElementById("library-picker");
      dialog.showModal();
      renderLibraryPicker();
    }

    function closeLibraryPicker() {
      const dialog = document.getElementById("library-picker");
      if (dialog.open) dialog.close();
    }

    document.getElementById("library-picker").addEventListener("close", () => {
      const opener = libraryPickerOpener;
      libraryPickerOpener = null;
      if (opener && document.contains(opener)) opener.focus();
    });

    // One form host for every add and edit form, including Checklists, day
    // bounds and Day Template entries: beside the day in #form-host at
    // 1080px and up, in the #sheet-backdrop dialog below that. Pickers
    // (Place, Gap) always use the dialog, so they stay native modal dialogs
    // at every width.
    function isWideLayout() {
      return window.matchMedia("(min-width: 1080px)").matches;
    }

    // Closing a form or dialog returns focus to its opener, or to the
    // nearest remaining item if the opener is gone (user story 56). A
    // re-render replaces the whole DOM subtree, so the opener node itself
    // is never still around; its descriptor is matched against the fresh
    // nodes instead.
    let sheetOpenerDescriptor = null;

    // The first item still on the page, in document order, preferring a real
    // item over the page chrome, so that focus lands somewhere a planner can
    // carry on from rather than on <body>.
    function focusNearestRemaining() {
      const candidate = document.querySelector(
        "[data-blocker-item], .flex-chip, .draft-chip, .todo-chip"
      );
      if (candidate) {
        candidate.focus();
        return;
      }
      for (const id of ["stamp-anchor", "stamp-flex", "stamp-draft", "stamp-todo", "submit"]) {
        const el = document.getElementById(id);
        if (el) {
          el.focus();
          return;
        }
      }
    }

    function openSheet(html, kind, isPicker) {
      sheetOpenerDescriptor = describeFocusable(document.activeElement);
      captureUnsavedFromOpenForm();
      const sheet = document.getElementById("sheet");
      sheet.innerHTML = html;
      const dialog = document.getElementById("sheet-backdrop");
      const host = document.getElementById("form-host");
      if (!isPicker && isWideLayout()) {
        if (dialog.open) dialog.close();
        host.hidden = false;
        host.appendChild(sheet);
      } else {
        host.hidden = true;
        dialog.appendChild(sheet);
        if (!dialog.open) dialog.showModal();
      }
      // A form host is open whether it rendered inline beside the day or as
      // a dialog; this class is the one state marker other code and tests
      // check for either case.
      dialog.classList.add("open");
      state.sheetOpen = true;
      state.sheetKind = kind || "edit";
      setChromeEnabled();
      const first = sheet.querySelector("[autofocus]") || sheet.querySelector("input, button");
      if (first) first.focus();
    }

    function closeSheet() {
      // mutate() calls this after every request whether or not a sheet was
      // ever open, so focus is only ever handed back when there was
      // something open to close -- otherwise a plain Undo would steal focus
      // away to "the nearest remaining item" for no reason.
      const wasOpen = state.sheetOpen;
      captureUnsavedFromOpenForm();
      const dialog = document.getElementById("sheet-backdrop");
      const host = document.getElementById("form-host");
      if (dialog.open) dialog.close();
      dialog.classList.remove("open");
      host.hidden = true;
      document.getElementById("sheet").innerHTML = "";
      state.sheetOpen = false;
      state.sheetKind = null;
      setChromeEnabled();
      if (!wasOpen) return;
      const descriptor = sheetOpenerDescriptor;
      sheetOpenerDescriptor = null;
      const opener = descriptor && document.querySelector(descriptor);
      if (opener) {
        opener.focus();
      } else {
        focusNearestRemaining();
      }
    }

    function durationFields(start, durationMin, startLabelId) {
      return '<div class="row">' +
        '<label' + (startLabelId ? ' id="' + startLabelId + '"' : "") + '>Start <input name="start" type="time" required value="' + esc(start || "") + '"></label>' +
        '<label class="timing-field" id="duration-label">Duration (min) <input name="duration_minutes" type="number" min="1" required value="' +
        esc(durationMin || "") + '"></label>' +
        '<label class="timing-field" id="end-label">Ends at <input name="end" type="time"></label>' +
        "</div>" +
        '<p class="field-error" id="end-error" hidden>End must be after start.</p>';
    }

    function setDurationMode(form, mode) {
      const asEnd = mode === "end";
      form.dataset.durationMode = mode;
      const durationLabel = form.querySelector("#duration-label");
      const endLabel = form.querySelector("#end-label");
      if (durationLabel) durationLabel.classList.toggle("is-authoritative", !asEnd);
      if (endLabel) endLabel.classList.toggle("is-authoritative", asEnd);
      if (form.duration_minutes) form.duration_minutes.required = !asEnd;
      if (form.end) form.end.required = asEnd;
      document.getElementById("end-error").hidden = true;
    }

    function initDurationToggle(form) {
      setDurationMode(form, "duration");
      form.addEventListener("input", event => {
        if (event.target.name === "duration_minutes") setDurationMode(form, "duration");
        if (event.target.name === "end") setDurationMode(form, "end");
        if (event.target.name === "start" || event.target.name === "end") {
          document.getElementById("end-error").hidden = true;
        }
        updateTimingCounterpart(form);
      });
      form.addEventListener("change", event => {
        if (event.target.name === "duration_minutes") setDurationMode(form, "duration");
        if (event.target.name === "end") setDurationMode(form, "end");
        updateTimingCounterpart(form);
      });
      updateTimingCounterpart(form);
    }

    function updateTimingCounterpart(form) {
      if (!form.start || !form.duration_minutes || !form.end) return;
      const start = form.start.value;
      if (!start) return;
      if (form.dataset.durationMode === "end") {
        if (!form.end.value) return;
        const duration = toWakeMin(clockValue(form.end), clockValue(start));
        if (duration > 0) form.duration_minutes.value = duration;
      } else {
        const duration = Number(form.duration_minutes.value);
        if (Number.isFinite(duration) && duration > 0) form.end.value = endClock(start, duration);
      }
    }

    function resolveDurationMinutes(form) {
      if (form.dataset.durationMode === "end") {
        const diff = toWakeMin(clockValue(form.end), clockValue(form.start));
        if (!(diff > 0)) {
          document.getElementById("end-error").hidden = false;
          return null;
        }
        return diff;
      }
      return Number(form.duration_minutes.value);
    }

    function formFields(name, start, durationMin) {
      return '<label>Name <input name="name" required value="' + esc(name || "") + '"></label>' +
        durationFields(start, durationMin);
    }

    function findAnchor(itemId) {
      return (state.current.anchors || []).find(item => item.id === itemId);
    }

    function findFlex(itemId) {
      return (state.current.flexes || []).find(item => item.id === itemId);
    }

    function findDraft(itemId) {
      return (state.current.drafts || []).find(item => item.id === itemId);
    }

    function findTodo(itemId) {
      return (state.current.todos || []).find(item => item.id === itemId);
    }

    function gapRows() {
      return railRows(state.current).filter(row => row.kind === "gap");
    }

    function sheetAddFlex() {
      openSheet(
        "<h2>Add Flex</h2><p class=\"hint\">Unplaced Flex lands in the tray. Place it whenever you notice a Gap.</p>" +
        "<form id=\"add-flex\">" +
        '<label>Name <input name="name" required></label>' +
        '<label>Duration (min) <input name="duration_minutes" type="number" min="1" required value="45"></label>' +
        checklistField("") +
        '<div class="actions"><button class="primary" type="submit">Add Flex</button>' +
        '<button type="button" class="ghost" data-close>Cancel</button></div></form>',
        "stamp"
      );
      registerUnsavedForm(document.getElementById("add-flex"), unsavedNewKey("flex"));
    }

    function sheetAddDraft() {
      openSheet(
        "<h2>Add Draft</h2><p class=\"hint\">Optional capture. Promote to Anchor or Flex, or Drop, before Submit.</p>" +
        "<form id=\"add-draft\">" +
        '<label>Name <input name="name" required></label>' +
        '<div class="actions"><button class="primary" type="submit">Add Draft</button>' +
        '<button type="button" class="ghost" data-close>Cancel</button></div></form>',
        "stamp"
      );
      registerUnsavedForm(document.getElementById("add-draft"), unsavedNewKey("draft"));
    }

    function sheetPromote(item) {
      const strippedName = item.stripped_name || item.name;
      const clashCaption = item.clash_caption || null;
      const suggestedStart = clashCaption ? "" : (item.suggested_start || "09:00");
      const suggestedEnd = item.suggested_end || null;
      // 30 mirrors DEFAULT_SUGGESTED_DURATION_MINUTES in tomorrow/session.py.
      const suggestedDuration = item.suggested_duration_minutes || 30;
      const defaultKind = item.default_kind || "anchor";
      openSheet(
        "<h2>Edit Draft · " + esc(item.name) + "</h2>" +
        '<form id="promote-draft" data-id="' + esc(item.id) + '" data-original-name="' + esc(item.name) + '" data-stripped-name="' + esc(strippedName) + '">' +
        '<label>Name <input name="name" required value="' + esc(strippedName) + '"></label>' +
        '<label>Promote to <select name="kind">' +
        '<option value="anchor"' + (defaultKind === "anchor" ? " selected" : "") + '>Anchor</option>' +
        '<option value="flex"' + (defaultKind === "flex" ? " selected" : "") + '>Flex</option>' +
        '<option value="todo">To-do</option>' +
        "</select></label>" +
        durationFields(suggestedStart, suggestedDuration, "promote-start-label") +
        (clashCaption ? '<p class="field-error" id="promote-clash-caption">' + esc(clashCaption) + "</p>" : "") +
        '<p class="hint" id="promote-flex-hint" hidden>Flex lands unplaced in the tray. Place it whenever you notice a Gap.</p>' +
        '<p class="hint" id="promote-todo-hint" hidden>To-do needs nothing else — its note carries over if it has one.</p>' +
        checklistField("") +
        '<div class="actions"><button class="primary" type="submit">Promote</button>' +
        '<button type="button" class="ghost" data-save-draft-name="' + esc(item.id) + '">Save name</button>' +
        '<button type="button" class="ghost" data-close>Cancel</button>' +
        '<button type="button" class="danger" data-drop-draft="' + esc(item.id) + '">Drop</button></div></form>'
      );
      const form = document.getElementById("promote-draft");
      initDurationToggle(form);
      if (suggestedEnd) {
        setDurationMode(form, "end");
        form.end.value = suggestedEnd;
      }
      form.name.addEventListener("input", () => markTouched(form, ["name"]));
      const kind = form.querySelector('[name="kind"]');
      kind.addEventListener("change", () => syncPromoteFields(form));
      syncPromoteFields(form);
      // A field the name-parse actually supplied must win over the same
      // field supplied by a matching Activity Template, so mark it touched
      // before suggestFromName runs (autofill only overwrites untouched
      // fields).
      const nameSuppliedFields = [];
      if (item.suggested_start) nameSuppliedFields.push("start");
      if (item.suggested_end) nameSuppliedFields.push("end");
      if (item.suggested_duration_minutes) nameSuppliedFields.push("duration_minutes");
      markTouched(form, nameSuppliedFields);
      suggestFromName(form);
      registerUnsavedForm(form, unsavedItemKey(item.id));
    }

    function sheetEditDraft(item) {
      sheetPromote(item);
    }

    function syncPromoteFields(form) {
      const asFlex = form.kind.value === "flex";
      const asTodo = form.kind.value === "todo";
      if (form.dataset.originalName !== undefined && !isTouched(form, "name")) {
        form.name.value = asTodo ? form.dataset.originalName : form.dataset.strippedName;
      }
      form.start.required = !asFlex && !asTodo;
      document.getElementById("promote-start-label").hidden = asFlex || asTodo;
      const endLabel = document.getElementById("end-label");
      if (endLabel) endLabel.hidden = asFlex || asTodo;
      const endError = document.getElementById("end-error");
      if (endError && (asFlex || asTodo)) endError.hidden = true;
      document.getElementById("promote-flex-hint").hidden = !asFlex;
      document.getElementById("promote-todo-hint").hidden = !asTodo;
      if (form.checklist) form.checklist.closest("label").hidden = asTodo;
      if (form.checklist_items) form.checklist_items.closest("label").hidden = asTodo;
      const row = form.querySelector(".row");
      if (row) row.hidden = asTodo;
      form.duration_minutes.required = !asTodo && form.dataset.durationMode !== "end";
      if ((asFlex || asTodo) && form.dataset.durationMode === "end") setDurationMode(form, "duration");
    }

    function sheetAddTodo() {
      openSheet(
        "<h2>Add To-do</h2><p class=\"hint\">No start, no duration — just something to do sometime tomorrow.</p>" +
        "<form id=\"add-todo\">" +
        '<label>Name <input name="name" required></label>' +
        '<label>Note <textarea name="note" rows="3"></textarea></label>' +
        '<div class="actions"><button class="primary" type="submit">Add To-do</button>' +
        '<button type="button" class="ghost" data-close>Cancel</button></div></form>',
        "stamp"
      );
      registerUnsavedForm(document.getElementById("add-todo"), unsavedNewKey("todo"));
    }

    function sheetEditActivity(item, currentKind) {
      const kind = currentKind || (item.start ? "anchor" : (item.duration_minutes ? "flex" : "todo"));
      const isAnchor = kind === "anchor";
      const isFlex = kind === "flex";
      const isTodo = kind === "todo";
      const start = item.start || (isAnchor ? "09:00" : "");
      const durationMin = item.duration_minutes || (isTodo ? "" : 30);
      const note = item.note || "";
      const canUnplace = isFlex && Boolean(item.start);

      openSheet(
        '<h2>Edit ' + (isAnchor ? "Anchor" : isFlex ? "Flex" : "To-do") + ' · ' + esc(item.name) + '</h2>' +
        '<form id="edit-activity" data-id="' + esc(item.id) + '" data-source-kind="' + esc(kind) + '">' +
        '<label>Name <input name="name" required value="' + esc(item.name) + '"></label>' +
        '<label>Type <select name="kind">' +
        '<option value="anchor"' + (isAnchor ? ' selected' : '') + '>Anchor</option>' +
        '<option value="flex"' + (isFlex ? ' selected' : '') + '>Flex</option>' +
        '<option value="todo"' + (isTodo ? ' selected' : '') + '>To-do</option>' +
        '</select></label>' +
        durationFields(start, durationMin, "edit-start-label") +
        '<label id="edit-note-label"' + (isTodo ? '' : ' hidden') + '>Note <textarea name="note" rows="3">' + esc(note) + '</textarea></label>' +
        checklistField(item.checklist, item.checklist_items) +
        '<div class="actions"><button class="primary" type="submit">Update</button>' +
        saveToLibraryButton(item, kind) +
        (canUnplace ? '<button type="button" class="ghost" data-unplace-activity="' + esc(item.id) + '">Unplace</button>' : '') +
        '<button type="button" class="ghost" data-close>Cancel</button>' +
        '<button type="button" class="danger" data-drop-activity="' + esc(item.id) + '" data-remove="' + esc(item.id) + '">Drop</button></div></form>'
      );

      const form = document.getElementById("edit-activity");
      initDurationToggle(form);
      const kindSelect = form.querySelector('[name="kind"]');
      kindSelect.addEventListener("change", () => syncEditFields(form));
      syncEditFields(form);

      const touchedFields = [];
      if (item.start) touchedFields.push("start");
      if (item.duration_minutes) touchedFields.push("duration_minutes");
      if (touchedFields.length) markTouched(form, touchedFields);
      suggestFromName(form);
      registerUnsavedForm(form, unsavedItemKey(item.id));
    }

    async function ensureTemplatePrefill(form) {
      if (!form || !form.name) return;
      try {
        const suggestion = await fetchActivitySuggestion(form.name.value.trim());
        if (!form.isConnected) return;
        if (suggestion) {
          if (suggestion.duration_minutes) form.dataset.suggestedDuration = suggestion.duration_minutes;
          if (suggestion.start) form.dataset.suggestedStart = suggestion.start;
          if (form.kind && (form.kind.value === "flex" || form.kind.value === "anchor")) {
            if (!form.duration_minutes.value || (form.duration_minutes.value === "30" && !isTouched(form, "duration_minutes"))) {
              if (suggestion.duration_minutes) form.duration_minutes.value = suggestion.duration_minutes;
            }
          }
          if (form.kind && form.kind.value === "anchor") {
            if (!form.start.value || (form.start.value === "09:00" && !isTouched(form, "start"))) {
              if (suggestion.start) form.start.value = suggestion.start;
            }
          }
        }
      } catch (e) {}
    }

    function syncEditFields(form) {
      const kind = form.kind.value;
      const asFlex = kind === "flex";
      const asTodo = kind === "todo";
      const asAnchor = kind === "anchor";

      const h2 = document.querySelector("#sheet h2");
      if (h2 && form.name) {
        h2.textContent = "Edit " + (asAnchor ? "Anchor" : asFlex ? "Flex" : "To-do") + " · " + form.name.value;
      }

      if (asFlex || asAnchor) {
        if (!form.duration_minutes.value) {
          form.duration_minutes.value = form.dataset.suggestedDuration || 30;
        }
      }
      if (asAnchor) {
        if (!form.start.value) {
          form.start.value = form.dataset.suggestedStart || "09:00";
        }
      }

      form.start.required = asAnchor;
      const startLabel = document.getElementById("edit-start-label");
      if (startLabel) startLabel.hidden = !asAnchor;

      const endLabel = document.getElementById("end-label");
      if (endLabel) endLabel.hidden = !asAnchor;
      const endError = document.getElementById("end-error");
      if (endError && !asAnchor) endError.hidden = true;

      const durationRow = form.querySelector(".row");
      if (durationRow) durationRow.hidden = asTodo;

      form.duration_minutes.required = !asTodo && form.dataset.durationMode !== "end";
      if (!asAnchor && form.dataset.durationMode === "end") {
        setDurationMode(form, "duration");
      }

      if (form.checklist) form.checklist.closest("label").hidden = asTodo;
      if (form.checklist_items) form.checklist_items.closest("label").hidden = asTodo;

      const noteLabel = document.getElementById("edit-note-label");
      if (noteLabel) noteLabel.hidden = !asTodo;

      const saveBtn = form.querySelector('[data-promote-checklist]');
      if (saveBtn) {
        saveBtn.hidden = asTodo;
        if (!asTodo) saveBtn.dataset.promoteChecklistKind = kind;
      }

      const unplaceBtn = form.querySelector('[data-unplace-activity]');
      if (unplaceBtn) unplaceBtn.hidden = form.kind.value !== "flex";

      ensureTemplatePrefill(form);
    }

    function sheetEditTodo(item) {
      sheetEditActivity(item, "todo");
    }

    // A Gap with nothing armed opens this picker (issue #190): the Gap's
    // range and duration, fitting Flex first with Start/End actions, and
    // non-fitting Flex disabled with the reason.
    function sheetGapPlace(gapStart, gapEnd, preferredOrientation = "start") {
      const wakeClock = state.current.bounds.wake;
      const gapDuration = toWakeMin(gapEnd, wakeClock) - toWakeMin(gapStart, wakeClock);
      const candidates = (state.current.flexes || [])
        .filter(item => !item.start)
        .map(item => ({
          item: item,
          duration: Number(item.duration_minutes != null ? item.duration_minutes : item.duration)
        }));
      const fitting = candidates.filter(candidate => candidate.duration <= gapDuration);
      const tooLong = candidates.filter(candidate => !(candidate.duration <= gapDuration));
      const rows = fitting
        .map((candidate, index) => gapPickerRow(candidate, {
          gapStart: gapStart,
          gapEnd: gapEnd,
          preferredOrientation: preferredOrientation,
          autofocus: index === 0
        }))
        .concat(tooLong.map(candidate => gapPickerRefusedRow(candidate, gapDuration)));
      openSheet(
        "<h2>Place into this Gap</h2>" +
        '<p class="hint">Gap ' + esc(gapStart) + "–" + esc(gapEnd) + " · " + esc(fmtDur(gapDuration)) +
        ". Choose a Flex to place at its start or its end.</p>" +
        '<div class="gap-place-list">' + (rows.join("") || "<span>No unplaced Flex.</span>") + "</div>" +
        '<div class="actions">' +
        '<button type="button" class="ghost" data-add-anchor-here="' + esc(gapStart) + '">Add an Anchor here</button>' +
        '<button type="button" class="ghost" data-close>Cancel</button></div>',
        "edit",
        true
      );
    }

    // Name and duration of one Flex in the Gap picker.
    function gapPickerLabel(item, duration) {
      return '<div class="gap-place-label"><strong>' + esc(item.name) + "</strong> · " +
        esc(fmtDur(duration)) + "</div>";
    }

    // A Flex that fits: the half of the Gap the owner aimed at is the primary
    // action, and on the first row it also takes focus.
    function gapPickerRow({ item, duration }, { gapStart, gapEnd, preferredOrientation, autofocus }) {
      const endStart = toClock(toMin(gapEnd) - duration);
      const action = (placement, start, label) => {
        const isPreferred = placement === preferredOrientation;
        let attrs = isPreferred ? ' class="primary" data-prioritized="true"' : ' class="ghost"';
        if (isPreferred && autofocus) attrs += " autofocus";
        return '<button type="button"' + attrs + ' data-place-at="' + esc(item.id) +
          '" data-start="' + esc(start) + '" data-placement="' + placement + '">' + label + "</button>";
      };
      return '<div class="gap-place-row" data-flex-id="' + esc(item.id) + '">' +
        gapPickerLabel(item, duration) +
        '<div class="actions">' +
        action("start", gapStart, "At start") +
        action("end", endStart, "At end") +
        "</div></div>";
    }

    // A Flex too long for the Gap: disabled, with the reason in words
    // (issue #190, story 10).
    function gapPickerRefusedRow({ item, duration }, gapDuration) {
      return '<div class="gap-place-row disabled" data-flex-id="' + esc(item.id) + '">' +
        gapPickerLabel(item, duration) +
        '<div class="gap-place-reason">Does not fit: ' + esc(fmtDur(duration)) +
        " needed, this Gap is " + esc(fmtDur(gapDuration)) + ".</div>" +
        '<div class="actions">' +
        '<button type="button" class="ghost" disabled aria-disabled="true">At start</button>' +
        '<button type="button" class="ghost" disabled aria-disabled="true">At end</button>' +
        "</div></div>";
    }

    function saveToLibraryButton(item, kind) {
      if (item.checklist_kind !== "literal") return "";
      return '<button type="button" class="ghost" data-promote-checklist="' +
        esc(item.id) + '" data-promote-checklist-kind="' + esc(kind) + '">Save to Library</button>';
    }

    function sheetEditFlex(item) {
      sheetEditActivity(item, "flex");
    }

    function sheetAddAnchor(start = "") {
      openSheet(
        "<h2>Add Anchor</h2><form id=\"add-anchor\">" +
        formFields("", start, 60) +
        checklistField("") +
        '<div class="actions"><button class="primary" type="submit">Add Anchor</button>' +
        '<button type="button" class="ghost" data-close>Cancel</button></div></form>',
        "stamp"
      );
      const form = document.getElementById("add-anchor");
      initDurationToggle(form);
      registerUnsavedForm(form, unsavedNewKey("anchor"));
    }

    function sheetEditAnchor(item) {
      sheetEditActivity(item, "anchor");
    }

    function templateEntryForm(kind, index, sourceKind) {
      const entry = kind === "activity"
        ? (state.templateDraft[sourceKind === "anchor" ? "anchors" : "flexes"][index] || {})
        : (state.templateDraft[kind === "anchor" ? "anchors" : "flexes"][index] || {});
      if (kind === "activity") {
        const options = (state.templateDraft.activityOptions || []).map(option =>
          '<option value="' + esc(option.id) + '"' + (option.id === entry.activity ? " selected" : "") + '>' +
          esc(option.name) + "</option>").join("");
        const checklistOptions = (state.templateDraft.checklists || []).map(option =>
          '<option value="' + esc(option.id) + '"' +
          (entry.checklist_overridden && option.id === entry.checklist ? " selected" : "") + ">" +
          esc(option.name) + "</option>").join("");
        openSheet(
          "<h2>" + (index === -1 ? "Add " : "Edit ") + "Activity Template</h2>" +
          '<form id="template-activity-entry" data-index="' + index + '" data-source-kind="' + (sourceKind || "") + '">' +
          '<label>Shared template <select name="activity" required>' + options + '</select></label>' +
          '<label>Shape <select name="shape"><option value="flex">Flex</option><option value="anchor">Anchor</option></select><button type="button" class="ghost" data-reset-field="shape">Reset</button></label>' +
          '<label>Name override (optional) <input name="name" value="' + esc(entry.name_overridden ? entry.name : "") + '"><button type="button" class="ghost" data-reset-field="name">Reset</button></label>' +
          '<label>Checklist override (optional) <select name="checklist"><option value="">Inherit</option>' + checklistOptions + '</select><button type="button" class="ghost" data-reset-field="checklist">Reset</button></label>' +
          '<label id="activity-start-label">Start override (Anchor) <input name="start" type="time" value="' + esc(entry.start || "") + '"><button type="button" class="ghost" data-reset-field="timing">Reset timing</button></label>' +
          '<label class="timing-field" id="activity-duration-label">Duration override <input name="duration" type="number" min="1" value="' + esc(entry.duration || "") + '"></label>' +
          '<label class="timing-field" id="activity-end-label">End override <input name="end" type="time" value="' + esc(entry.end || "") + '"></label>' +
          '<p class="hint">Leave an override blank to inherit. Resetting shape also resets its timing.</p>' +
          '<div class="actions"><button class="primary" type="submit">Update</button>' +
          (index >= 0 && (sourceKind === "anchor" || entry.shape === "anchor") ? '<button type="button" class="ghost" id="template-make-flex" data-index="' + index + '" data-activity="true">Make Flex</button>' : '') +
          (index >= 0 ? '<button type="button" class="danger" id="template-drop-entry" data-index="' + index + '" data-kind="' + (sourceKind || "anchor") + '">Drop</button>' : '') +
          '<button type="button" class="ghost" data-close>Cancel</button></div></form>',
          "edit"
        );
        document.querySelector("#template-activity-entry [name=shape]").value = entry.shape || "flex";
        const activityForm = document.getElementById("template-activity-entry");
        activityForm.dataset.durationMode = entry.end ? "end" : "duration";
        function syncActivityTemplateShape() {
          const isAnchor = activityForm.elements.shape.value === "anchor";
          const startLabel = document.getElementById("activity-start-label");
          const endLabel = document.getElementById("activity-end-label");
          if (startLabel) startLabel.hidden = !isAnchor;
          if (endLabel) endLabel.hidden = !isAnchor;
        }
        function updateActivityTemplateTiming() {
          syncActivityTemplateShape();
          const duration = activityForm.elements.duration;
          const end = activityForm.elements.end;
          const start = activityForm.elements.start.value;
          const asEnd = activityForm.dataset.durationMode === "end";
          document.getElementById("activity-duration-label").classList.toggle("is-authoritative", !asEnd);
          document.getElementById("activity-end-label").classList.toggle("is-authoritative", asEnd);
          if (!start) return;
          if (asEnd && end.value) {
            const span = toWakeMin(clockValue(end), clockValue(activityForm.elements.start));
            if (span > 0) duration.value = span;
          } else if (!asEnd && Number(duration.value) > 0) {
            end.value = endClock(start, Number(duration.value));
          }
        }
        activityForm.addEventListener("input", event => {
          if (event.target.name === "duration") activityForm.dataset.durationMode = "duration";
          if (event.target.name === "end") activityForm.dataset.durationMode = "end";
          if (["start", "duration", "end"].includes(event.target.name)) {
            activityForm.dataset.timingTouched = "1";
            if (event.target.name === "start") activityForm.elements.shape.value = event.target.value ? "anchor" : "flex";
            updateActivityTemplateTiming();
          }
        });
        activityForm.elements.shape.addEventListener("change", () => {
          activityForm.dataset.timingTouched = "1";
          if (activityForm.elements.shape.value === "flex") {
            const duration = Number(activityForm.elements.duration.value);
            if (duration > 0) activityForm.elements.duration.value = duration;
          }
          updateActivityTemplateTiming();
        });
        updateActivityTemplateTiming();
        return;
      }
      const duration = entry.duration || entry.duration_minutes || "";
      const timing = kind === "anchor"
        ? formFields(entry.name || "", entry.start || "", duration)
        : '<label>Name <input name="name" required value="' + esc(entry.name || "") + '"></label>' +
          '<label>Duration (min) <input name="duration_minutes" type="number" min="1" required value="' + esc(duration) + '"></label>';
      openSheet(
        "<h2>" + (index === -1 ? "Add " : "Edit ") + (kind === "anchor" ? "Anchor" : "Flex") + "</h2>" +
        '<form id="template-entry" data-kind="' + kind + '" data-index="' + index + '">' +
        timing +
        checklistField(entry.checklist, undefined, false) +
        '<div class="actions"><button class="primary" type="submit">Update</button>' +
        (index >= 0 && kind === "anchor" ? '<button type="button" class="ghost" id="template-make-flex" data-index="' + index + '">Make Flex</button>' : '') +
        (index >= 0 ? '<button type="button" class="danger" id="template-drop-entry" data-index="' + index + '" data-kind="' + kind + '">Drop</button>' : '') +
        '<button type="button" class="ghost" data-close>Cancel</button></div></form>',
        "edit"
      );
      if (kind === "anchor") {
        const form = document.getElementById("template-entry");
        initDurationToggle(form);
        const authority = entry.end ? "end" : "duration";
        form.end.value = entry.end || (entry.start && duration ? endClock(entry.start, duration) : "");
        setDurationMode(form, authority);
      }
    }

    // Marks every item that overlaps another, in place. Every pair is
    // compared, not only neighbours in start order, so a short Anchor wholly
    // inside a long one is caught too (spec #176).
    function markOverlaps(items, wakeClock) {
      const span = item => [toWakeMin(item.start, wakeClock), toWakeMin(item.end, wakeClock)];
      items.forEach(item => { item.overlap = false; });
      for (let i = 0; i < items.length; i += 1) {
        for (let j = i + 1; j < items.length; j += 1) {
          const [startA, endA] = span(items[i]);
          const [startB, endB] = span(items[j]);
          if (startA < endB && startB < endA) {
            items[i].overlap = true;
            items[j].overlap = true;
          }
        }
      }
    }

    // Row-building (gaps, overlap clustering into lanes, sizing) is the
    // shared pure rail.js module (issue #185); this just shapes the
    // Day Template's draft Anchors into the flat occupied-item list it expects.
    // Templates have no server-side conflict list, so their only warning --
    // overlapping Anchors -- is marked here.
    function templateRailRows() {
      const occupied = (state.templateDraft.anchors || []).map((item, index) => {
        const durationMin = item.end
          ? toWakeMin(item.end, item.start)
          : Number(item.duration || item.duration_minutes || 0);
        const end = item.end || endClock(item.start, durationMin);
        return {
          kind: "anchor",
          originalIndex: index,
          name: item.name || (item.activity ? ("Activity: " + item.activity) : "Anchor"),
          start: item.start,
          durationMin: durationMin,
          end: end,
          checklist: item.checklist,
          daily: Boolean(item.daily),
          activity: item.activity
        };
      });
      markOverlaps(occupied, state.templateDraft.bounds.wake);
      return buildRailRows(occupied, state.templateDraft.bounds);
    }

    // Renders one draft Day Template Anchor's block.
    function renderTemplateBlock(item, wakeClock, heightPx, posStyle) {
      const startLabel = clockLabel(item.start, wakeClock);
      const endLabel = item.end ? clockLabel(item.end, wakeClock) : item.end;
      const checklistLabel = checklistName(item.checklist);
      const dailyTag = item.daily ? '<span class="daily-tag">🔁 daily</span>' : "";
      const style = blockStyle(heightPx, posStyle);
      return '<button type="button" class="block anchor' + (item.overlap ? " conflict" : "") +
        '" data-template-entry="' +
        (item.activity ? "activity" : "anchor") + '" data-template-source-kind="anchor" data-template-index="' +
        item.originalIndex + '" style="' + style + '">' +
        '<div class="block-title">' + esc(item.name) + dailyTag + "</div>" +
        (checklistLabel ? '<div class="block-checklist">' + esc(checklistLabel) + "</div>" : "") +
        (item.overlap ? '<div class="conflict-label">⚠ Overlap</div>' : "") +
        '<div class="block-range">' + esc(startLabel) + "–" + esc(endLabel) +
        " · " + esc(fmtDur(item.durationMin)) + "</div></button>";
    }

    // Display name of an unplaced Day Template entry.
    function templateEntryName(entry, index, source) {
      if (source === "daily") return entry.name;
      return entry.name || (entry.activity ? "Activity: " + entry.activity : "Flex " + (index + 1));
    }

    // Duration in minutes of an unplaced Day Template entry. A template Flex
    // carries `duration`; a Daily Activity comes from the Library with
    // `duration_minutes`.
    function templateEntryDuration(entry, source) {
      if (source === "daily") return Number(entry.duration_minutes || entry.duration) || 0;
      return Number(entry.duration || entry.duration_minutes) || 0;
    }

    // Name and duration of the armed Flex or Daily Activity in Day Template
    // mode, or null when nothing is armed.
    function templateArmedFlexInfo() {
      const armed = state.templateArmedFlex;
      if (!armed || !state.templateDraft) return null;
      const entries = armed.source === "flex"
        ? (state.templateDraft.flexes || [])
        : (state.templateDraft.dailyActivities || []);
      const entry = entries[armed.index];
      if (!entry) return null;
      return {
        name: templateEntryName(entry, armed.index, armed.source),
        duration: templateEntryDuration(entry, armed.source)
      };
    }

    function renderTemplateEntries() {
      const focusCapture = captureRerenderFocus();
      clearGapHover();
      renderBounds(state.templateDraft.bounds);
      const wakeClock = state.templateDraft.bounds.wake;
      const rail = document.getElementById("rail");
      const rows = templateRailRows();
      const heights = computeRowHeights(rows, railAvailableHeightPx());
      const armedInfo = templateArmedFlexInfo();

      const rowsHtml = rows.map((row, index) => {
        const h = heights[index];
        if (row.kind === "gap") {
          return renderGapRow(row, h, armedInfo, 'data-template-gap="true"');
        }
        return renderClusterRow(row, h, (item, itemHeight, posStyle) =>
          renderTemplateBlock(item, wakeClock, itemHeight, posStyle));
      }).join("");
      rail.innerHTML = rowsHtml + renderHourTicks(rows, heights, state.templateDraft.bounds);

      renderArmedBar();
      renderTemplateTray();
      restoreRerenderFocus(focusCapture);
    }

    function renderTemplateTray() {
      const tray = document.getElementById("tray");
      tray.className = "tray";
      const flexes = state.templateDraft.flexes || [];
      const daily = state.templateDraft.dailyActivities || [];
      const totalCount = flexes.length + daily.length;
      if (!totalCount) {
        tray.classList.add("empty");
        tray.innerHTML = "No unplaced Flex or Daily Activities.";
        return;
      }
      tray.classList.remove("empty");
      const flexChips = flexes.map((entry, index) => {
        const isArmed = state.templateArmedFlex && state.templateArmedFlex.source === "flex" && state.templateArmedFlex.index === index;
        const armedClass = isArmed ? " armed" : "";
        const dailyTag = entry.daily ? '<span class="daily-tag">🔁 daily</span>' : "";
        const name = templateEntryName(entry, index, "flex");
        return '<div class="flex-chip' + armedClass + '" data-template-chip="true" data-source="flex" data-index="' + index + '">' +
          '<span class="name">' + esc(name) + dailyTag + '</span>' +
          '<span class="meta">' + esc(fmtDur(templateEntryDuration(entry, "flex"))) + ' · unplaced</span>' +
          '<div class="ops">' +
          '<button type="button" data-template-action="edit" data-source="flex" data-index="' + index + '" aria-label="Edit ' + esc(name) + '">Edit</button>' +
          '<button type="button" data-template-action="place" data-source="flex" data-index="' + index + '" aria-label="Place ' + esc(name) + '">Place</button>' +
          '<button type="button" data-template-action="change-duration" data-source="flex" data-index="' + index + '" aria-label="Change duration of ' + esc(name) + '">Change Duration</button>' +
          '<button type="button" data-template-action="drop" data-source="flex" data-index="' + index + '" aria-label="Drop ' + esc(name) + '">Drop</button>' +
          '</div></div>';
      });

      const dailyChips = daily.map((entry, index) => {
        const isArmed = state.templateArmedFlex && state.templateArmedFlex.source === "daily" && state.templateArmedFlex.index === index;
        const armedClass = isArmed ? " armed" : "";
        const name = templateEntryName(entry, index, "daily");
        return '<div class="flex-chip' + armedClass + '" data-template-chip="true" data-source="daily" data-index="' + index + '">' +
          '<span class="name">' + esc(name) + '<span class="daily-tag">🔁 daily</span></span>' +
          '<span class="meta">' + esc(fmtDur(templateEntryDuration(entry, "daily"))) + ' · unplaced</span>' +
          '<div class="ops">' +
          '<button type="button" data-template-action="place" data-source="daily" data-index="' + index + '" aria-label="Place ' + esc(name) + '">Place</button>' +
          '<button type="button" data-template-action="change-duration" data-source="daily" data-index="' + index + '" aria-label="Change duration of ' + esc(name) + '">Change Duration</button>' +
          '<button type="button" data-template-action="drop" data-source="daily" data-index="' + index + '" aria-label="Drop ' + esc(name) + '">Drop</button>' +
          '</div></div>';
      });

      tray.innerHTML =
        '<p class="tray-hint">Place / Change Duration / Drop any time</p>' +
        '<div class="tray-chips">' + flexChips.concat(dailyChips).join("") + '</div>';
    }

    function placeTemplateArmedFlex(start) {
      clearGapHover();
      if (!state.templateArmedFlex) return;
      const { source, index } = state.templateArmedFlex;
      state.templateArmedFlex = null;
      const placed = source === "flex"
        ? state.templateDraft.flexes[index]
        : state.templateDraft.dailyActivities[index];
      if (source === "flex") {
        const entry = state.templateDraft.flexes.splice(index, 1)[0];
        entry.start = start;
        entry.shape = "anchor";
        delete entry.end;
        state.templateDraft.anchors.push(entry);
      } else if (source === "daily") {
        const item = state.templateDraft.dailyActivities.splice(index, 1)[0];
        state.templateDraft.anchors.push({
          activity: item.id,
          name: item.name,
          start: start,
          duration: item.duration_minutes,
          checklist: item.checklist,
          shape: "anchor",
          daily: true
        });
      }
      markTemplateDirty();
      renderTemplateEntries();
      announce(placementMessage(templateEntryName(placed, index, source), start, state.templateDraft.bounds.wake));
    }

    function templateSheetChangeDuration(source, index) {
      const item = source === "flex"
        ? state.templateDraft.flexes[index]
        : state.templateDraft.dailyActivities[index];
      const dur = item.duration || item.duration_minutes || 30;
      openSheet(
        "<h2>Change Duration · " + esc(item.name || ("Activity: " + item.activity)) + "</h2>" +
        '<form id="template-change-duration" data-source="' + source + '" data-index="' + index + '">' +
        '<label>Duration (min) <input name="duration" type="number" min="1" required value="' + esc(dur) + '"></label>' +
        '<div class="actions"><button class="primary" type="submit">Update</button>' +
        '<button type="button" class="ghost" data-close>Cancel</button></div></form>',
        "edit"
      );
    }

    function renderBounds(bounds) {
      document.getElementById("wake-cap").textContent = "↑ " + bounds.wake + " wake";
      document.getElementById("sleep-cap").textContent =
        clockLabel(bounds.sleep, bounds.wake) + " sleep ↓";
    }

    function sheetEditBound(which) {
      const bounds = state.templateMode ? state.templateDraft.bounds : state.current.bounds;
      const value = bounds[which];
      const label = which === "wake" ? "Wake" : "Sleep";
      openSheet(
        "<h2>Edit " + label + "</h2><form id=\"edit-bounds\" data-which=\"" + which + "\">" +
        "<label>" + label + ' <input name="clock" type="time" required value="' + esc(value) + '"></label>' +
        '<div class="actions"><button class="primary" type="submit">Update</button>' +
        '<button type="button" class="ghost" data-close>Cancel</button></div></form>'
      );
      if (!state.templateMode) {
        registerUnsavedForm(document.getElementById("edit-bounds"), unsavedBoundKey(which));
      }
    }

    let mutating = false;
    // `onError` replaces the default refusal message in the sheet. `reopen`
    // replaces the default close-on-success: Draft and To-do forms stay open
    // and empty, ready for the next item (story 44), while Anchor and Flex
    // keep closing after saving. `unsavedKey` names the unsaved record this
    // request saves or removes, so success can clear it (stories 16, 17).
    async function mutate(path, payload, { onError, reopen, unsavedKey } = {}) {
      if (mutating || sessionClosed) return null;
      mutating = true;
      const submitButton = document.querySelector("#sheet button[type='submit']");
      if (submitButton) submitButton.disabled = true;
      try {
        const response = await fetchOrServerDown(path, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload)
        }, () => mutate(path, payload));
        if (!response) return null;
        const data = await response.json();
        if (!response.ok) {
          if (onError) {
            onError(data);
          } else {
            showSheetError(data.error || "Something went wrong.");
          }
          return null;
        }
        // Clear before rendering, so the marks this render draws already
        // leave out the record this request just saved or removed. Any other
        // form that is open keeps its own input, captured as it closes.
        if (unsavedKey) clearUnsavedRecord(unsavedKey);
        render(data);
        if (reopen) reopen(); else closeSheet();
        return data;
      } finally {
        mutating = false;
        if (submitButton) submitButton.disabled = false;
      }
    }

    // Issue #179: a Flex refusal names the reason and, when the server offers
    // a next free start, a one-click fix beside the message -- in the sheet
    // when a form is open, in the toast when the refusal came from the rail.
    function showFitRefusal(data, placeAtOfferedStart) {
      const message = (data && data.error) || "Something went wrong.";
      const offeredStart = data && data.next_free_start;
      const fixLabel = offeredStart ? "Place at " + offeredStart : null;
      const fix = offeredStart ? placeAtOfferedStart : null;
      // A toast raised while a <dialog> is open as a native modal (the Gap
      // picker, issue #190) is inert -- the dialog's top layer blocks it
      // from ever being clicked -- so this always has to land inside the
      // sheet while one is open, in or out of a <form>.
      if (state.sheetOpen) {
        showSheetError(message, fixLabel, fix);
      } else {
        showToast(message, fix ? { label: fixLabel, onClick: fix } : null);
      }
    }

    function showSheetError(message, actionLabel, onAction) {
      const sheet = document.getElementById("sheet");
      // The Gap picker (issue #190) has no <form>, just buttons; the error
      // then anchors to the sheet itself instead of a form.
      const container = sheet.querySelector("form") || sheet;
      let el = container.querySelector(".field-error");
      if (!el) {
        el = document.createElement("p");
        el.className = "field-error";
        container.insertBefore(el, container.firstChild);
      }
      // Refusals are announced (issue #193): the message appears in a form
      // the planner is already in, where nothing else would speak it.
      el.setAttribute("role", "alert");
      el.textContent = message;
      el.hidden = false;
      const staleAction = container.querySelector(".field-error-fix");
      if (staleAction) staleAction.remove();
      if (actionLabel && onAction) {
        const actionButton = document.createElement("button");
        actionButton.type = "button";
        actionButton.className = "ghost field-error-fix";
        actionButton.textContent = actionLabel;
        actionButton.addEventListener("click", onAction);
        el.insertAdjacentElement("afterend", actionButton);
      }
    }

    async function loadSession() {
      const templateQuery = new URLSearchParams(window.location.search).get("template");
      if (templateQuery !== null) {
        state.templateMode = true;
        const templateId = templateQuery === "new" ? "" : templateQuery;
        const response = await request("/api/template?id=" + encodeURIComponent(templateId));
        const template = await response.json();
        document.querySelector(".kicker").textContent = "Day Template";
        document.getElementById("plan-date").textContent = template.name || "New Template";
        document.getElementById("flexcol-heading").textContent = "Unplaced Flex & Daily Activities";
        document.getElementById("weather").textContent = "Reusable template · changes stay in template mode";
        const strip = document.getElementById("weather-hourly-strip");
        if (strip) { strip.hidden = true; strip.innerHTML = ""; }
        document.getElementById("template-editor").hidden = false;
        document.getElementById("template-editor").elements.name.value = template.name;
        document.getElementById("template-editor").elements.weekday.value = template.weekday || "";
        state.templateDraft = {
          anchors: (template.anchors || []).map(entry => ({...entry})),
          flexes: (template.flexes || []).map(entry => ({...entry})),
          bounds: {...template.bounds},
          activityOptions: template.activity_templates || [],
          dailyActivities: (template.daily_activities || []).map(entry => ({...entry})),
          checklists: template.checklists || []
        };
        state.templateInitial = cloneTemplate({
          template,
          draft: state.templateDraft
        });
        state.templateDirty = false;
        state.templateArmedFlex = null;
        document.body.classList.add("template-mode");
        renderTemplateEntries();
        document.getElementById("template-offer").hidden = true;
        document.getElementById("submit").hidden = true;
        document.getElementById("undo").hidden = true;
        document.getElementById("redo").hidden = true;
        document.getElementById("reset").hidden = true;
        document.getElementById("template-mode-label").textContent =
          "Reusable Day Template · " + (template.template_id || "new");
        document.getElementById("template-editor").onsubmit = async (event) => {
          event.preventDefault();
          const form = new FormData(event.target);
          const result = await request("/api/template", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
              action: "save",
              template_id: template.template_id,
              name: form.get("name"),
              weekday: form.get("weekday") || null,
              wake: state.templateDraft.bounds.wake,
              sleep: state.templateDraft.bounds.sleep,
              anchors: state.templateDraft.anchors,
              flexes: state.templateDraft.flexes
            })
          }).then((r) => r.json());
          if (result.error) {
            alert(result.error);
            return;
          }
          document.getElementById("template-saved").textContent = "Saved";
          state.templateDirty = false;
          state.templateInitial = cloneTemplate({template: result, draft: state.templateDraft});
          window.history.replaceState({}, "", "/?template=" + encodeURIComponent(result.template_id));
        };
        return;
      }
      const response = await request("/api/session");
      render(await response.json());
      if (navigator.geolocation && !state.locationRequested) {
        state.locationRequested = true;
        navigator.geolocation.getCurrentPosition(
          async (pos) => {
            try {
              const locRes = await request("/api/location", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                  latitude: pos.coords.latitude,
                  longitude: pos.coords.longitude,
                }),
              });
              if (locRes.ok) {
                render(await locRes.json());
              }
            } catch (err) {
              // Silently ignore geolocation failure
            }
          },
          () => {
            // Geolocation permission declined or unavailable, silently ignored
          },
          { timeout: 10000 }
        );
      }
    }

    async function dropFlex(itemId) {
      const item = findFlex(itemId);
      state.armedFlexId = state.armedFlexId === itemId ? null : state.armedFlexId;
      const data = await mutate("/api/drop", { kind: "flex", id: itemId }, { unsavedKey: unsavedItemKey(itemId) });
      if (data) showDropToast(item, "Flex");
    }

    async function dropDraft(itemId) {
      const item = findDraft(itemId);
      const data = await mutate("/api/drop", { kind: "draft", id: itemId }, { unsavedKey: unsavedItemKey(itemId) });
      if (data) showDropToast(item, "Draft");
    }

    async function placeFlexAt(itemId, start) {
      clearGapHover();
      const item = findFlex(itemId);
      state.armedFlexId = null;
      const data = await mutate("/api/place", { id: itemId, start: start }, {
        onError: refusal => {
          showFitRefusal(refusal, () => placeFlexAt(itemId, refusal.next_free_start));
        }
      });
      if (data) announce(placementMessage(item && item.name, start, data.bounds.wake));
    }

    // What a placement says: the item and where it landed, for the announcer.
    function placementMessage(name, start, wakeClock) {
      return "Placed " + (name || "Flex") + " at " + clockLabel(start, wakeClock) + ".";
    }

    async function promoteChecklist(itemId, itemKind) {
      const name = window.prompt("Save this checklist to the Library as:");
      if (name === null) return;
      if (!name.trim()) {
        showSheetError("Checklist name cannot be blank.");
        return;
      }
      await mutate("/api/promote-checklist", { id: itemId, kind: itemKind, name: name });
    }

    document.getElementById("stamp-anchor").addEventListener("click", () => {
      if (state.templateMode && state.templateDraft) {
        templateEntryForm("anchor", -1);
      } else {
        sheetAddAnchor();
      }
    });
    document.getElementById("stamp-flex").addEventListener("click", () => {
      if (state.templateMode && state.templateDraft) {
        templateEntryForm("flex", -1);
      } else {
        sheetAddFlex();
      }
    });
    document.getElementById("stamp-draft").addEventListener("click", sheetAddDraft);
    document.getElementById("stamp-todo").addEventListener("click", sheetAddTodo);
    document.getElementById("stamp-library").addEventListener("click", openLibraryPicker);
    document.getElementById("library-picker-close").addEventListener("click", closeLibraryPicker);
    document.getElementById("wake-cap").addEventListener("click", () => sheetEditBound("wake"));
    document.getElementById("sleep-cap").addEventListener("click", () => sheetEditBound("sleep"));

    function clearGapHover(gap) {
      if (gap) {
        gap.classList.remove("hover-start", "hover-end");
        const cta = gap.querySelector(".cta");
        if (cta) {
          const isArmed = (state.armedFlexId && gap.matches("[data-kind='gap']")) ||
                          (state.templateArmedFlex && gap.matches("[data-template-gap]"));
          cta.textContent = isArmed ? "Place here" : "Place Flex";
        }
      } else {
        document.querySelectorAll(".gap.hover-start, .gap.hover-end").forEach(clearGapHover);
      }
    }

    document.getElementById("rail").addEventListener("mousemove", event => {
      const gap = event.target.closest("[data-kind='gap'], [data-template-gap]");
      if (!gap) {
        clearGapHover();
        return;
      }
      const isArmed = (state.armedFlexId && gap.matches("[data-kind='gap']")) ||
                      (state.templateArmedFlex && gap.matches("[data-template-gap]"));
      if (!isArmed) {
        clearGapHover(gap);
        return;
      }
      const rect = gap.getBoundingClientRect();
      const isBottom = rect.height > 0 && (event.clientY - rect.top) >= (rect.height / 2);
      const cta = gap.querySelector(".cta");
      if (isBottom) {
        gap.classList.remove("hover-start");
        gap.classList.add("hover-end");
        if (cta) cta.textContent = "Place at end";
      } else {
        gap.classList.remove("hover-end");
        gap.classList.add("hover-start");
        if (cta) cta.textContent = "Place at start";
      }
    });

    document.getElementById("rail").addEventListener("mouseleave", () => {
      clearGapHover();
    });

    document.getElementById("rail").addEventListener("mouseout", event => {
      const gap = event.target.closest("[data-kind='gap'], [data-template-gap]");
      if (gap && (!event.relatedTarget || !gap.contains(event.relatedTarget))) {
        clearGapHover(gap);
      }
    });

    // The start an item of `duration` takes when placed at a Gap's start, or
    // flush against its end.
    function gapPlacementStart(gap, duration, atEnd) {
      if (!atEnd) return gap.dataset.start;
      return toClock(toMin(gap.dataset.end) - duration);
    }

    // Places the armed Flex at a Gap's start or end. Non-fitting Gaps are
    // `disabled` in the DOM (issue #190), so this assumes it already fits.
    function placeArmedFlexInGap(gap, atEnd) {
      const info = armedFlexInfo();
      if (!info) return;
      placeFlexAt(state.armedFlexId, gapPlacementStart(gap, info.duration, atEnd));
    }

    document.getElementById("rail").addEventListener("click", event => {
      if (!state.current) return;
      const gap = event.target.closest("[data-kind='gap']");
      if (gap) {
        const rect = gap.getBoundingClientRect();
        const isBottom = rect.height > 0 && (event.clientY - rect.top) >= (rect.height / 2);
        if (state.armedFlexId) {
          placeArmedFlexInGap(gap, isBottom);
          return;
        }
        sheetGapPlace(gap.dataset.start, gap.dataset.end, isBottom ? "end" : "start");
        return;
      }
      const block = event.target.closest("[data-kind]");
      if (!block) return;
      if (block.dataset.kind === "anchor") {
        const item = findAnchor(block.dataset.id);
        if (item) sheetEditAnchor(item);
        return;
      }
      if (block.dataset.kind === "flex") {
        const item = findFlex(block.dataset.id);
        if (item) sheetEditFlex(item);
      }
    });

    document.getElementById("drafts").addEventListener("click", event => {
      const dropId = event.target.dataset.dropDraft;
      if (dropId) {
        dropDraft(dropId);
        return;
      }
      const promoteId = event.target.dataset.promote;
      if (promoteId) {
        const item = findDraft(promoteId);
        if (item) sheetPromote(item);
        return;
      }
      const editId = event.target.dataset.editDraft;
      if (!editId) return;
      const item = findDraft(editId);
      if (item) sheetEditDraft(item);
    });

    document.getElementById("tray").addEventListener("click", event => {
      if (state.templateMode && state.templateDraft) {
        const actionBtn = event.target.closest("[data-template-action]");
        if (actionBtn) {
          event.stopPropagation();
          const action = actionBtn.dataset.templateAction;
          const source = actionBtn.dataset.source;
          const index = Number(actionBtn.dataset.index);
          if (action === "place") {
            if (state.templateArmedFlex && state.templateArmedFlex.source === source && state.templateArmedFlex.index === index) {
              state.templateArmedFlex = null;
            } else {
              state.templateArmedFlex = { source, index };
            }
            renderTemplateEntries();
            return;
          }
          if (action === "edit") {
            if (source === "flex") {
              const entry = state.templateDraft.flexes[index];
              templateEntryForm(entry.activity ? "activity" : "flex", index, "flex");
            } else if (source === "daily") {
              const item = state.templateDraft.dailyActivities[index];
              const entry = {
                activity: item.id,
                name: item.name,
                duration: item.duration_minutes,
                checklist: item.checklist,
                shape: "flex",
                daily: true
              };
              state.templateDraft.dailyActivities.splice(index, 1);
              state.templateDraft.flexes.push(entry);
              markTemplateDirty();
              templateEntryForm("activity", state.templateDraft.flexes.length - 1, "flex");
            }
            return;
          }
          if (action === "change-duration") {
            templateSheetChangeDuration(source, index);
            return;
          }
          if (action === "drop") {
            if (source === "flex") {
              state.templateDraft.flexes.splice(index, 1);
            } else if (source === "daily") {
              state.templateDraft.dailyActivities.splice(index, 1);
            }
            if (state.templateArmedFlex && state.templateArmedFlex.source === source && state.templateArmedFlex.index === index) {
              state.templateArmedFlex = null;
            }
            markTemplateDirty();
            renderTemplateEntries();
            return;
          }
        }
        const chip = event.target.closest("[data-template-chip]");
        if (chip) {
          event.stopPropagation();
          const source = chip.dataset.source;
          const index = Number(chip.dataset.index);
          if (state.templateArmedFlex && state.templateArmedFlex.source === source && state.templateArmedFlex.index === index) {
            state.templateArmedFlex = null;
          } else {
            state.templateArmedFlex = { source, index };
          }
          renderTemplateEntries();
          return;
        }
        return;
      }
      const dropId = event.target.dataset.drop;
      if (dropId) {
        event.stopPropagation();
        dropFlex(dropId);
        return;
      }
      const placeId = event.target.dataset.place;
      if (placeId) {
        event.stopPropagation();
        state.armedFlexId = state.armedFlexId === placeId ? null : placeId;
        if (state.current) render(state.current);
        return;
      }
      const editId = event.target.dataset.editFlex;
      if (editId) {
        event.stopPropagation();
        const item = findFlex(editId);
        if (item) sheetEditFlex(item);
        return;
      }
      const chip = event.target.closest("[data-arm]");
      if (!chip) return;
      state.armedFlexId = state.armedFlexId === chip.dataset.arm ? null : chip.dataset.arm;
      if (state.current) render(state.current);
    });

    async function dropTodo(itemId) {
      const item = findTodo(itemId);
      const data = await mutate("/api/drop", { kind: "todo", id: itemId }, { unsavedKey: unsavedItemKey(itemId) });
      if (data) showDropToast(item, "To-do");
    }

    document.getElementById("todos-tray").addEventListener("click", event => {
      const dropId = event.target.dataset.dropTodo;
      if (dropId) {
        event.stopPropagation();
        dropTodo(dropId);
        return;
      }
      const chip = event.target.closest("[data-edit-todo]");
      if (!chip) return;
      const item = findTodo(chip.dataset.editTodo);
      if (item) sheetEditTodo(item);
    });

    document.getElementById("sheet-backdrop").addEventListener("click", event => {
      if (event.target.id === "sheet-backdrop") {
        closeSheet();
      }
    });

    document.getElementById("sheet").addEventListener("click", async event => {
      if (event.target.dataset.discardUnsaved !== undefined) {
        event.preventDefault();
        const form = event.target.closest("form");
        if (form) discardUnsavedForm(form);
        return;
      }
      if (event.target.dataset.close !== undefined) {
        closeSheet();
        return;
      }
      const addAnchorHereStart = event.target.dataset.addAnchorHere;
      if (addAnchorHereStart !== undefined) {
        sheetAddAnchor(addAnchorHereStart);
        return;
      }
      const resetField = event.target.dataset.resetField;
      if (resetField) {
        event.preventDefault();
        const form = event.target.form;
        if (resetField === "timing") {
          form.start.value = "";
          form.duration.value = "";
        } else if (resetField === "shape") {
          const option = (state.templateDraft.activityOptions || []).find(
            item => item.id === form.activity.value
          );
          form.shape.value = option && option.is_anchor_shaped ? "anchor" : "flex";
          form.start.value = "";
          form.duration.value = "";
          form.shape.dispatchEvent(new Event("change"));
        } else {
          form[resetField].value = "";
        }
        markTemplateDirty();
        return;
      }
      if (event.target.id === "template-make-flex") {
        event.preventDefault();
        const index = Number(event.target.dataset.index);
        const isActivity = event.target.dataset.activity === "true";
        if (index >= 0 && index < state.templateDraft.anchors.length) {
          const entry = state.templateDraft.anchors.splice(index, 1)[0];
          delete entry.start;
          delete entry.end;
          entry.shape = "flex";
          state.templateDraft.flexes.push(entry);
          markTemplateDirty();
          closeSheet();
          renderTemplateEntries();
        }
        return;
      }
      if (event.target.id === "template-drop-entry") {
        event.preventDefault();
        const index = Number(event.target.dataset.index);
        const kind = event.target.dataset.kind;
        const list = kind === "anchor" ? state.templateDraft.anchors : state.templateDraft.flexes;
        if (index >= 0 && index < list.length) {
          list.splice(index, 1);
          markTemplateDirty();
          closeSheet();
          renderTemplateEntries();
        }
        return;
      }
      const unplaceActivityBtn = event.target.closest ? event.target.closest("[data-unplace-activity]") : null;
      const unplaceId = unplaceActivityBtn ? unplaceActivityBtn.dataset.unplaceActivity : event.target.dataset?.unplaceActivity;
      if (unplaceId) {
        event.preventDefault();
        closeSheet();
        await mutate("/api/unplace", { id: unplaceId });
        return;
      }
      const dropActivityId = event.target.dataset.dropActivity;
      if (dropActivityId) {
        event.preventDefault();
        const form = document.getElementById("edit-activity");
        const kind = (form && form.kind && form.kind.value) || (form && form.dataset.sourceKind) || "anchor";
        const name = (form && form.name && form.name.value) || "Item";
        const data = await mutate("/api/edit", { kind: kind, id: dropActivityId, remove: true }, { unsavedKey: unsavedItemKey(dropActivityId) });
        if (data) showUndoToast(`Dropped “${name}”`);
        return;
      }
      const removeId = event.target.dataset.remove;
      if (removeId) {
        event.preventDefault();
        await mutate("/api/edit", { kind: "anchor", id: removeId, remove: true });
        return;
      }
      const dropId = event.target.dataset.drop;
      if (dropId) {
        event.preventDefault();
        await dropFlex(dropId);
        return;
      }
      const dropDraftId = event.target.dataset.dropDraft;
      if (dropDraftId) {
        event.preventDefault();
        await dropDraft(dropDraftId);
        return;
      }
      const saveDraftNameId = event.target.dataset.saveDraftName;
      if (saveDraftNameId) {
        event.preventDefault();
        const form = document.getElementById("promote-draft");
        await mutate("/api/edit", { kind: "draft", id: saveDraftNameId, name: form.name.value },
          { unsavedKey: unsavedItemKey(saveDraftNameId) });
        return;
      }
      const dropTodoId = event.target.dataset.dropTodo;
      if (dropTodoId) {
        event.preventDefault();
        await dropTodo(dropTodoId);
        return;
      }
      const placeAtBtn = event.target.closest ? event.target.closest("[data-place-at]") : null;
      const placeAt = placeAtBtn ? placeAtBtn.dataset.placeAt : event.target.dataset?.placeAt;
      if (placeAt) {
        event.preventDefault();
        await placeFlexAt(placeAt, (placeAtBtn || event.target).dataset.start);
        return;
      }
      const promoteChecklistId = event.target.dataset.promoteChecklist;
      if (promoteChecklistId) {
        event.preventDefault();
        await promoteChecklist(promoteChecklistId, event.target.dataset.promoteChecklistKind);
      }
    });

    // Places the armed template Flex/Daily Activity at a Gap's start or end.
    // Non-fitting Gaps are `disabled` in the DOM (issue #190).
    function placeTemplateArmedFlexInGap(gap, atEnd) {
      const info = templateArmedFlexInfo();
      if (!info) return;
      placeTemplateArmedFlex(gapPlacementStart(gap, info.duration, atEnd));
    }

    document.getElementById("rail").addEventListener("click", event => {
      if (state.templateMode && state.templateDraft) {
        const gap = event.target.closest("[data-template-gap]");
        if (gap) {
          const rect = gap.getBoundingClientRect();
          const isBottom = rect.height > 0 && (event.clientY - rect.top) >= (rect.height / 2);
          placeTemplateArmedFlexInGap(gap, isBottom);
          return;
        }
      }
      const target = event.target.closest("[data-template-add], [data-template-entry]");
      if (!target) return;
      const addKind = target.dataset.templateAdd;
      if (addKind && state.templateDraft) {
        templateEntryForm(addKind, -1);
        return;
      }
      const kind = target.dataset.templateEntry;
      const index = target.dataset.templateIndex;
      if (kind && index !== undefined && state.templateDraft) {
        templateEntryForm(kind, Number(index), target.dataset.templateSourceKind);
      }
    });

    // On a focused Gap, Enter places at the start and Shift+Enter at the
    // end (issue #190, story 51). A non-fitting Gap is `disabled` and so
    // cannot hold focus, so this only ever fires for a Gap that fits.
    document.getElementById("rail").addEventListener("keydown", event => {
      if (event.key !== "Enter") return;
      const sessionGap = event.target.closest("[data-kind='gap']");
      if (sessionGap && state.armedFlexId) {
        event.preventDefault();
        placeArmedFlexInGap(sessionGap, event.shiftKey);
        return;
      }
      const templateGap = event.target.closest("[data-template-gap]");
      if (templateGap && state.templateArmedFlex) {
        event.preventDefault();
        placeTemplateArmedFlexInGap(templateGap, event.shiftKey);
      }
    });

    document.getElementById("sheet").addEventListener("input", event => {
      const form = event.target.form;
      if (!form) return;
      if (event.target.dataset.checklistSelect === "1") {
        // Attaching a Library Checklist from the select prefills the rows
        // editor with its rows, overwriting whatever was typed there.
        markTouched(form, ["checklist"]);
        if (form.checklist_items) {
          form.checklist_items.value = checklistRows(event.target.value).join("\n");
          delete form.checklist_items.dataset.touched;
        }
        return;
      }
      if (SUGGESTIBLE_FIELDS.includes(event.target.name)) {
        markTouched(form, [event.target.name]);
        if (event.target.name === "checklist_items") markTouched(form, ["checklist"]);
        return;
      }
      if (event.target.name === "name") suggestFromName(form);
    });

    document.getElementById("sheet").addEventListener("submit", async event => {
      event.preventDefault();
      const form = event.target;
      if (form.id === "add-anchor") {
        if (state.templateMode && state.templateDraft) {
          templateEntryForm("anchor", -1);
          return;
        }
        const duration = resolveDurationMinutes(form);
        if (duration === null) return;
        await mutate("/api/add", {
          kind: "anchor",
          name: form.name.value,
          start: clockValue(form.start),
          duration_minutes: duration,
          checklist: checklistPayload(form),
          checklist_items: checklistItemsPayload(form)
        }, { unsavedKey: unsavedNewKey("anchor") });
        return;
      }
      if (form.id === "template-entry") {
        const entries = form.dataset.kind === "anchor" ? state.templateDraft.anchors : state.templateDraft.flexes;
        const duration = form.dataset.kind === "anchor"
          ? resolveDurationMinutes(form)
          : Number(form.duration_minutes.value);
        if (duration === null) return;
        const entry = form.dataset.kind === "anchor"
          ? {name: form.name.value, start: clockValue(form.start), checklist: checklistPayload(form)}
          : {name: form.name.value, checklist: checklistPayload(form)};
        if (form.dataset.kind === "anchor" && form.dataset.durationMode === "end") {
          entry.end = clockValue(form.end);
        } else {
          entry.duration = duration;
        }
        if (!duration) return;
        const index = Number(form.dataset.index);
        if (index === -1) entries.push(entry);
        else entries[index] = entry;
        markTemplateDirty();
        closeSheet();
        renderTemplateEntries();
        return;
      }
      if (form.id === "template-activity-entry") {
        const value = name => form.elements[name].value.trim();
        const entry = {
          activity: form.elements.activity.value,
          shape: form.elements.shape.value,
        };
        if (value("name")) entry.name = value("name");
        if (value("checklist")) entry.checklist = value("checklist");
        const timingTouched = form.dataset.timingTouched === "1";
        if (timingTouched) {
          if (entry.shape === "anchor" && value("start")) entry.start = value("start");
          const duration = Number(value("duration"));
          const end = value("end");
          if (entry.shape === "anchor" && value("start") && form.dataset.durationMode === "end" && end) {
            entry.end = end;
            delete entry.duration;
          } else if (duration > 0) {
            entry.duration = duration;
            delete entry.end;
          }
          if (entry.shape === "flex") {
            delete entry.start;
            delete entry.end;
          }
        }
        const entries = entry.shape === "anchor" ? state.templateDraft.anchors : state.templateDraft.flexes;
        const old = Number(form.dataset.index);
        if (old >= 0) {
          const source = form.dataset.sourceKind === "anchor" ? state.templateDraft.anchors : state.templateDraft.flexes;
          source.splice(old, 1);
        }
        entries.push(entry);
        markTemplateDirty();
        closeSheet();
        renderTemplateEntries();
        return;
      }
      if (form.id === "template-change-duration") {
        const source = form.dataset.source;
        const index = Number(form.dataset.index);
        const dur = Number(form.duration.value);
        if (dur > 0) {
          if (source === "flex") {
            state.templateDraft.flexes[index].duration = dur;
            delete state.templateDraft.flexes[index].duration_minutes;
          } else if (source === "daily") {
            const item = state.templateDraft.dailyActivities.splice(index, 1)[0];
            state.templateDraft.flexes.push({
              activity: item.id,
              name: item.name,
              duration: dur,
              checklist: item.checklist,
              shape: "flex",
              daily: true,
              timing_overridden: true
            });
          }
          markTemplateDirty();
          closeSheet();
          renderTemplateEntries();
        }
        return;
      }
      if (form.id === "add-flex") {
        if (state.templateMode && state.templateDraft) {
          templateEntryForm("flex", -1);
          return;
        }
        await mutate("/api/add", {
          kind: "flex",
          name: form.name.value,
          duration_minutes: Number(form.duration_minutes.value),
          checklist: checklistPayload(form),
          checklist_items: checklistItemsPayload(form)
        }, { unsavedKey: unsavedNewKey("flex") });
        return;
      }
      if (form.id === "add-draft") {
        await mutate("/api/add", {
          kind: "draft",
          name: form.name.value
        }, { reopen: sheetAddDraft, unsavedKey: unsavedNewKey("draft") });
        return;
      }
      if (form.id === "promote-draft") {
        const payload = { id: form.dataset.id, kind: form.kind.value, name: form.name.value };
        if (form.kind.value !== "todo") {
          const duration = resolveDurationMinutes(form);
          if (duration === null) return;
          payload.duration_minutes = duration;
          payload.checklist = checklistPayload(form);
          payload.checklist_items = checklistItemsPayload(form);
          if (form.kind.value === "anchor") payload.start = clockValue(form.start);
        }
        await mutate("/api/promote", payload, { unsavedKey: unsavedItemKey(form.dataset.id) });
        return;
      }
      if (form.id === "add-todo") {
        await mutate("/api/add", {
          kind: "todo",
          name: form.name.value,
          note: form.note.value
        }, { reopen: sheetAddTodo, unsavedKey: unsavedNewKey("todo") });
        return;
      }
      if (form.id === "edit-draft") {
        await mutate("/api/edit", {
          kind: "draft",
          id: form.dataset.id,
          name: form.name.value
        });
        return;
      }
      if (form.id === "edit-activity" || form.id === "edit-anchor" || form.id === "edit-flex" || form.id === "edit-todo") {
        const kind = form.kind ? form.kind.value : (form.id === "edit-anchor" ? "anchor" : form.id === "edit-flex" ? "flex" : "todo");
        const payload = {
          kind: kind,
          id: form.dataset.id,
          name: form.name.value
        };
        if (kind === "todo") {
          payload.note = form.note ? form.note.value : "";
        } else {
          const duration = resolveDurationMinutes(form);
          if (duration === null) return;
          payload.duration_minutes = duration;
          if (kind === "anchor") {
            payload.start = clockValue(form.start);
          }
          payload.checklist = checklistPayload(form);
          payload.checklist_items = checklistItemsPayload(form);
        }
        await mutate("/api/edit", payload, { unsavedKey: unsavedItemKey(form.dataset.id) });
        return;
      }
      if (form.id === "edit-bounds") {
        if (state.templateMode) {
          state.templateDraft.bounds[form.dataset.which] = clockValue(form.clock);
          renderBounds(state.templateDraft.bounds);
          markTemplateDirty();
          closeSheet();
          return;
        }
        const payload = { kind: "bounds" };
        payload[form.dataset.which] = clockValue(form.clock);
        await mutate("/api/edit", payload, { unsavedKey: unsavedBoundKey(form.dataset.which) });
      }
    });

    // Single letters are ignored in inputs, text areas, selects, editable
    // content and open dialogs (acceptance criterion; stories 16, 58).
    function isTypingTarget(target) {
      return !!(target && (
        target.tagName === "INPUT" ||
        target.tagName === "TEXTAREA" ||
        target.tagName === "SELECT" ||
        target.isContentEditable
      ));
    }

    // Whether any native modal dialog (the form host or a picker) is open.
    function isAnyDialogOpen() {
      return Array.prototype.some.call(document.querySelectorAll("dialog"), dialog => dialog.open);
    }

    // The form inside the open form host that `target` sits in, or null when
    // no form is open or focus is outside it. Cmd/Ctrl+Enter saves that form
    // and otherwise Submits (story 28).
    function focusedFormInSheet(target) {
      if (!state.sheetOpen) return null;
      const sheet = document.getElementById("sheet");
      return sheet.contains(target) ? target.closest("form") : null;
    }

    document.addEventListener("keydown", event => {
      if (sessionClosed) return;
      const key = event.key.toLowerCase();
      const modifier = event.metaKey || event.ctrlKey;
      // Cmd/Ctrl+Enter saves the open form when focus is inside it, and
      // otherwise Submits (acceptance criterion; story 28). Undo and Redo
      // keep their own keys below.
      if (modifier && event.key === "Enter") {
        const openForm = focusedFormInSheet(event.target);
        if (openForm) {
          event.preventDefault();
          openForm.requestSubmit();
          return;
        }
        if (!state.templateMode) {
          event.preventDefault();
          trySubmit();
        }
        return;
      }
      // Esc closes an open dialog, then the form, then disarms (acceptance
      // criterion; story 57): each press backs out one layer. The Library
      // picker is the only dialog that is not the form host, so it comes
      // first; the form host covers both its wide inline and its narrow
      // dialog rendering.
      if (event.key === "Escape") {
        if (document.getElementById("library-picker").open) {
          closeLibraryPicker();
        } else if (state.sheetOpen) {
          closeSheet();
        } else if (isFlexArmed()) {
          disarmFlex();
        }
        return;
      }
      if (!modifier) {
        if (state.sheetOpen || isAnyDialogOpen()) return;
        if (isTypingTarget(event.target)) return;
        if (key === "a") {
          event.preventDefault();
          if (state.templateMode && state.templateDraft) {
            templateEntryForm("anchor", -1);
          } else {
            sheetAddAnchor();
          }
        } else if (key === "f") {
          event.preventDefault();
          if (state.templateMode && state.templateDraft) {
            templateEntryForm("flex", -1);
          } else {
            sheetAddFlex();
          }
        } else if (key === "d" && !state.templateMode) {
          event.preventDefault();
          sheetAddDraft();
        } else if (key === "t" && !state.templateMode) {
          event.preventDefault();
          sheetAddTodo();
        }
        return;
      }
      const redo = (key === "z" && event.shiftKey) || (key === "y" && event.ctrlKey);
      if (key !== "z" && !(key === "y" && event.ctrlKey)) return;
      if (isTypingTarget(event.target) && key === "z" && !event.shiftKey) return;
      if (sessionUndoBlocked()) return;
      if (redo) {
        if (!state.current || !state.current.can_redo) return;
        event.preventDefault();
        mutate("/api/redo", {});
        return;
      }
      if (!state.current || !state.current.can_undo) return;
      event.preventDefault();
      mutate("/api/undo", {});
    });

    let submitting = false;
    const submitButton = document.getElementById("submit");
    const SUBMIT_LABEL = submitButton.textContent;

    function resetSubmitButton() {
      submitting = false;
      submitButton.disabled = false;
      submitButton.textContent = SUBMIT_LABEL;
    }

    async function trySubmit() {
      if (submitting || sessionClosed) return;
      captureUnsavedFromOpenForm();
      // Unsaved input never submits: the planner is sent to that form to save
      // or discard it first (user story 17).
      for (const key of Object.keys(state.unsaved)) {
        if (openUnsavedForm(key)) {
          showToast("Save or discard your changes here first.");
          return;
        }
        delete state.unsaved[key];
        refreshUnsavedMarks();
      }
      state.submitAttempted = true;
      const blockers = (state.current && state.current.blockers) || [];
      if (blockers.length > 0) {
        render(state.current);
        return;
      }
      submitting = true;
      submitButton.disabled = true;
      submitButton.textContent = "Writing Plan…";
      const response = await fetchOrServerDown("/api/submit", { method: "POST" }, trySubmit);
      if (!response) {
        resetSubmitButton();
        return;
      }
      if (response.status === 409) {
        render(await response.json());
        resetSubmitButton();
        return;
      }
      if (!response.ok) {
        resetSubmitButton();
        return;
      }
      enterClosingState();
    }

    submitButton.addEventListener("click", trySubmit);

    document.getElementById("blockers").addEventListener("click", event => {
      const button = event.target.closest("[data-focus-item]");
      if (button) focusBlockedItem(button.dataset.focusItem);
    });

    document.getElementById("reset").addEventListener("click", async () => {
      if (sessionClosed) return;
      const response = await fetchOrServerDown(
        "/api/reset", { method: "POST" }, () => document.getElementById("reset").click()
      );
      if (!response) return;
      render(await response.json());
      showUndoToast("Session reset");
    });

    document.getElementById("undo").addEventListener("click", () => {
      if (sessionUndoBlocked()) return;
      mutate("/api/undo", {});
    });
    document.getElementById("redo").addEventListener("click", () => {
      if (sessionUndoBlocked()) return;
      mutate("/api/redo", {});
    });

    document.getElementById("template-yes").addEventListener("click", () => {
      mutate("/api/template", { action: "apply" });
    });
    document.getElementById("template-no").addEventListener("click", () => {
      mutate("/api/template", { action: "decline" });
    });

    const toastEl = document.getElementById("toast");
    if (toastEl) {
      toastEl.addEventListener("click", hideToast);
    }

    const serverDownRetryEl = document.getElementById("server-down-retry");
    if (serverDownRetryEl) {
      serverDownRetryEl.addEventListener("click", () => {
        if (pendingRetry) pendingRetry();
      });
    }

    loadSession();
