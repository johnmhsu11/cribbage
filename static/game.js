"use strict";

// ── Constants ────────────────────────────────────────────────
const SUIT_SYMBOLS = { H: "♥", D: "♦", C: "♣", S: "♠" };
const RED_SUITS = new Set(["H", "D"]);
const PHASE_LABELS = {
  start:                "Welcome",
  discard:              "Discard Phase",
  cut:                  "Cut the Deck",
  pegging:              "Pegging",
  counting_player_hand: "Count Your Hand",
  counting_player_crib: "Count Your Crib",
  round_over:           "Round Over — Counting",
  game_over:            "Game Over",
};

// ── State ────────────────────────────────────────────────────
let state = null;
let selectedIndices = [];
let logLength = 0;
let prevPlayPileLength = 0;
let pendingComputerTurn = null;
let countingSelected = [];   // card indices selected during interactive counting

// ── API helpers ──────────────────────────────────────────────
async function fetchState() {
  try {
    const res = await fetch("/api/state");
    state = await res.json();
    render(state);
    scheduleComputerTurnIfNeeded(state);
  } catch (e) {
    console.error("fetchState error", e);
  }
}

async function sendAction(action, data = null) {
  // Cancel any pending computer-turn timer when user takes an action
  if (action !== "computer_turn") {
    clearTimeout(pendingComputerTurn);
    pendingComputerTurn = null;
  }
  try {
    const res = await fetch("/api/action", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, data }),
    });
    const json = await res.json();
    if (json.error) {
      appendLogEntry({ text: "⚠ " + json.error, type: "info" });
      return;
    }
    state = json;
    render(state);
    scheduleComputerTurnIfNeeded(state);
  } catch (e) {
    console.error("sendAction error", e);
  }
}

function scheduleComputerTurnIfNeeded(s) {
  if (s.phase === "pegging" && s.pegging_turn === "computer") {
    pendingComputerTurn = setTimeout(() => sendAction("computer_turn"), 750);
  }
}

// ── Master render ────────────────────────────────────────────
function render(s) {
  updateScoreboard(s);
  updatePhaseBanner(s);

  const isInteractiveCounting =
    s.phase === "counting_player_hand" || s.phase === "counting_player_crib";

  const isSummaryCounting =
    (s.phase === "round_over" || s.phase === "game_over") &&
    s.counting_results && s.counting_results.player_hand;

  const showCounting = isInteractiveCounting || isSummaryCounting;

  document.getElementById("play-view").style.display    = showCounting ? "none" : "flex";
  document.getElementById("counting-view").style.display = showCounting ? "flex" : "none";

  if (isInteractiveCounting) {
    renderInteractiveCountingView(s);
  } else if (isSummaryCounting) {
    renderSummaryCountingView(s);
  } else {
    renderPlayerHand(s);
    renderComputerHand(s);
    renderStarterCard(s);
    renderPlayPile(s);
    renderCrib(s);
  }

  updateActionButtons(s);
  appendNewLogEntries(s.messages);
  updateStartOverlay(s);
}

// ── Scoreboard ───────────────────────────────────────────────
function updateScoreboard(s) {
  document.getElementById("player-score-num").textContent   = s.player_score;
  document.getElementById("computer-score-num").textContent = s.computer_score;
  document.getElementById("player-bar").style.width   = (s.player_score  / 121 * 100) + "%";
  document.getElementById("computer-bar").style.width = (s.computer_score / 121 * 100) + "%";
}

// ── Phase banner ─────────────────────────────────────────────
function updatePhaseBanner(s) {
  document.getElementById("phase-label").textContent =
    PHASE_LABELS[s.phase] || s.phase;
  document.getElementById("round-label").textContent =
    s.round_num ? `Round ${s.round_num}` : "";
  document.getElementById("dealer-label").textContent =
    s.dealer ? `Dealer: ${s.dealer === "player" ? "You" : "Computer"}` : "";
}

// ── Card factory ─────────────────────────────────────────────
function makeCard(card, { selected = false, playable = true, isStarter = false, countingSelected: cSelected = false } = {}) {
  const el = document.createElement("div");
  el.className = "card";

  if (card.hidden) {
    el.classList.add("hidden-card");
    return el;
  }

  const isRed = RED_SUITS.has(card.suit);
  el.classList.add(isRed ? "red" : "black");
  if (selected)    el.classList.add("selected");
  if (cSelected)   el.classList.add("counting-selected");
  if (!playable)   el.classList.add("unplayable");
  if (isStarter)   el.classList.add("starter-highlight");

  const symbol = SUIT_SYMBOLS[card.suit] || card.suit;
  el.innerHTML = `
    <span class="card-rank">${card.rank}</span>
    <span class="card-suit-center">${symbol}</span>
    <span class="card-rank bottom">${card.rank}</span>
  `;
  return el;
}

// ── Player hand ──────────────────────────────────────────────
function renderPlayerHand(s) {
  const container = document.getElementById("player-hand");
  container.innerHTML = "";
  selectedIndices = selectedIndices.filter(i => i < s.player_hand.length);

  const hint = document.getElementById("player-hint");

  if (s.phase === "discard") {
    hint.textContent = "— click 2 cards to discard";
    s.player_hand.forEach((card, i) => {
      const el = makeCard(card, { selected: selectedIndices.includes(i) });
      el.addEventListener("click", () => handleDiscard(i, s));
      container.appendChild(el);
    });
  } else if (s.phase === "pegging" && s.pegging_turn === "player") {
    hint.textContent = s.player_can_play ? "— click a card to play" : "— no playable card, say Go";
    s.player_hand.forEach((card, i) => {
      const canPlay = card.value + s.count <= 31;
      const el = makeCard(card, { playable: canPlay });
      if (canPlay) {
        el.addEventListener("click", () => sendAction("play", i));
      }
      container.appendChild(el);
    });
  } else {
    hint.textContent = "";
    s.player_hand.forEach(card => container.appendChild(makeCard(card)));
  }
}

// ── Computer hand ─────────────────────────────────────────────
function renderComputerHand(s) {
  const container = document.getElementById("computer-hand");
  container.innerHTML = "";
  s.computer_hand.forEach(card => container.appendChild(makeCard(card)));
  document.getElementById("computer-card-count").textContent =
    s.computer_hand.length ? `${s.computer_hand.length}` : "";
}

// ── Starter card ─────────────────────────────────────────────
function renderStarterCard(s) {
  const container = document.getElementById("starter-card");
  container.innerHTML = "";
  if (s.starter) container.appendChild(makeCard(s.starter));
}

// ── Play pile ────────────────────────────────────────────────
function renderPlayPile(s) {
  const container = document.getElementById("play-pile");
  container.innerHTML = "";
  s.play_pile.forEach(card => container.appendChild(makeCard(card)));
  document.getElementById("count-display").textContent = s.count;

  // Animate the newest card if the pile grew
  if (s.play_pile.length > prevPlayPileLength) {
    const cards = container.querySelectorAll(".card");
    if (cards.length > 0) cards[cards.length - 1].classList.add("card-entering");
  }
  prevPlayPileLength = s.play_pile.length;
}

// ── Crib ─────────────────────────────────────────────────────
function renderCrib(s) {
  const container = document.getElementById("crib-cards");
  container.innerHTML = "";
  document.getElementById("crib-owner-label").textContent =
    !s.dealer ? "—" : s.crib_owner === "player" ? "Yours" : "Computer's";

  if (s.crib_revealed && s.crib.length) {
    s.crib.forEach(card => container.appendChild(makeCard(card)));
  } else if (s.phase === "cut" || s.phase === "pegging") {
    for (let i = 0; i < 4; i++) container.appendChild(makeCard({ hidden: true }));
  }
}

// ── Discard click handler ─────────────────────────────────────
function handleDiscard(idx, s) {
  if (s.phase !== "discard") return;
  if (selectedIndices.includes(idx)) {
    selectedIndices = selectedIndices.filter(i => i !== idx);
  } else if (selectedIndices.length < 2) {
    selectedIndices.push(idx);
  }
  renderPlayerHand(s);
  updateDiscardButton();
}

function updateDiscardButton() {
  const btn = document.getElementById("btn-discard");
  const n = selectedIndices.length;
  btn.textContent = n === 2 ? "Discard Selected (2/2)" : `Discard Selected (${n}/2)`;
  if (state && state.phase === "discard") btn.style.display = "block";
  btn.disabled = n !== 2;
  btn.style.opacity = n === 2 ? "1" : "0.6";
}

// ── Action buttons ────────────────────────────────────────────
function show(id) { document.getElementById(id).style.display = "block"; }
function hide(id) { document.getElementById(id).style.display = "none"; }

function updateActionButtons(s) {
  hide("btn-discard");
  hide("btn-cut");
  hide("btn-go");
  hide("btn-next-round");
  hide("btn-new-game");

  const hint = document.getElementById("action-hint");

  if (s.phase === "start") {
    hint.textContent = "";
  } else if (s.phase === "discard") {
    hint.textContent = "Select 2 cards, then click Discard.";
    show("btn-discard");
    updateDiscardButton();
  } else if (s.phase === "cut") {
    hint.textContent = "Cut the deck to reveal the starter card.";
    show("btn-cut");
  } else if (s.phase === "pegging") {
    if (s.pegging_turn === "player") {
      if (s.player_can_play) {
        hint.textContent = "Click a card in your hand to play it.";
      } else {
        hint.textContent = "No playable card — say Go.";
        show("btn-go");
      }
    } else {
      hint.textContent = "Computer is playing…";
    }
  } else if (s.phase === "counting_player_hand" || s.phase === "counting_player_crib") {
    // Buttons are inside the counting view; just clear the hint
    hint.textContent = "";
  } else if (s.phase === "round_over") {
    hint.textContent = "Review the scoring below, then continue.";
    show("btn-next-round");
  } else if (s.phase === "game_over") {
    hint.textContent = s.winner === "player"
      ? "🎉 Congratulations — You Win!"
      : "Computer wins. Better luck next time!";
    document.getElementById("btn-new-game").textContent = "Play Again";
    show("btn-new-game");
  }
}

// ── Interactive counting view ─────────────────────────────────
function renderInteractiveCountingView(s) {
  const view = document.getElementById("counting-view");
  view.innerHTML = "";

  const what = s.interactive_what;
  const title = what === "player_hand" ? "Your Hand" : "Your Crib";
  const totalPossible = (s.pending_combos || []).reduce((sum, c) => sum + c.points, 0);

  // ── Main section
  const section = document.createElement("div");
  section.className = "counting-hand-section";

  // Header
  const header = document.createElement("div");
  header.className = "counting-section-header";
  header.innerHTML =
    `<span class="counting-title">Count ${title}</span>` +
    `<span class="counting-score">${s.interactive_score} / ${totalPossible} pts</span>`;
  section.appendChild(header);

  // Instruction
  const inst = document.createElement("p");
  inst.className = "counting-instruction";
  inst.textContent = "Select cards that form a scoring combination, then click Score.";
  section.appendChild(inst);

  // Cards row (selectable)
  const cardsRow = document.createElement("div");
  cardsRow.className = "counting-cards-row";

  const handSize = s.interactive_hand.length - 1; // last is starter
  s.interactive_hand.forEach((card, idx) => {
    const isStarter = idx === handSize;
    const isSelected = countingSelected.includes(idx);
    const el = makeCard(card, { isStarter, countingSelected: isSelected });
    el.style.cursor = "pointer";
    el.addEventListener("click", () => {
      if (countingSelected.includes(idx)) {
        countingSelected = countingSelected.filter(i => i !== idx);
      } else {
        countingSelected.push(idx);
      }
      renderInteractiveCountingView(s);
    });
    // Separator before starter
    if (isStarter) {
      const sep = document.createElement("span");
      sep.className = "starter-sep";
      sep.textContent = "+";
      cardsRow.appendChild(sep);
    }
    cardsRow.appendChild(el);
  });
  section.appendChild(cardsRow);

  // Buttons row
  const btnRow = document.createElement("div");
  btnRow.className = "counting-btn-row";

  const scoreBtn = document.createElement("button");
  scoreBtn.className = "btn btn-primary";
  scoreBtn.textContent = "Score Selected";
  const canScore = countingSelected.length >= 1;
  scoreBtn.disabled = !canScore;
  scoreBtn.style.opacity = canScore ? "1" : "0.6";
  scoreBtn.addEventListener("click", () => {
    if (countingSelected.length < 1) return;
    const selected = countingSelected.map(i => ({
      rank: s.interactive_hand[i].rank,
      suit: s.interactive_hand[i].suit,
    }));
    countingSelected = [];
    sendAction("score_combo", selected);
  });
  btnRow.appendChild(scoreBtn);

  const doneBtn = document.createElement("button");
  doneBtn.className = "btn btn-secondary";
  doneBtn.textContent = "Done Counting";
  doneBtn.addEventListener("click", () => {
    countingSelected = [];
    sendAction("done_counting");
  });
  btnRow.appendChild(doneBtn);

  section.appendChild(btnRow);
  view.appendChild(section);

  // ── Claimed combos list
  const claimed = (s.pending_combos || []).filter(c => c.claimed);
  if (claimed.length > 0) {
    const claimedSection = document.createElement("div");
    claimedSection.className = "counting-hand-section";
    const claimedHeader = document.createElement("div");
    claimedHeader.className = "counting-section-header";
    claimedHeader.innerHTML = `<span class="counting-title">Found</span>`;
    claimedSection.appendChild(claimedHeader);

    const combosDiv = document.createElement("div");
    combosDiv.className = "counting-combos";
    claimed.forEach(combo => {
      const typeLabels = {
        fifteen: "Fifteen",
        pair: "Pair",
        run: `Run of ${combo.cards.length}`,
        flush: "Flush",
        nobs: "Nobs",
      };
      combosDiv.appendChild(
        makeComboRow(typeLabels[combo.type] || combo.type, combo.cards, combo.points)
      );
    });
    claimedSection.appendChild(combosDiv);
    view.appendChild(claimedSection);
  }

  // ── Unclaimed combos hint (show what's available without revealing them)
  // We don't show unclaimed combos — player must find them themselves
}

// ── Summary counting view (round_over / game_over) ────────────
function renderSummaryCountingView(s) {
  const view = document.getElementById("counting-view");
  view.innerHTML = "";

  const cr = s.counting_results;
  const nonDealer = s.dealer === "player" ? "computer" : "player";

  // Build section list in official order (non-dealer first)
  const sections = [];
  if (nonDealer === "player") {
    sections.push({
      title: "Your Hand",
      cards: cr.player_hand,
      score: cr.player_hand_score,
      combos: cr.player_hand_combos,
      comboResults: cr.player_hand_combo_results,
    });
    sections.push({
      title: "Computer's Hand",
      cards: cr.computer_hand,
      score: cr.computer_hand_score,
      combos: cr.computer_hand_combos,
      comboResults: null,
    });
  } else {
    sections.push({
      title: "Computer's Hand",
      cards: cr.computer_hand,
      score: cr.computer_hand_score,
      combos: cr.computer_hand_combos,
      comboResults: null,
    });
    sections.push({
      title: "Your Hand",
      cards: cr.player_hand,
      score: cr.player_hand_score,
      combos: cr.player_hand_combos,
      comboResults: cr.player_hand_combo_results,
    });
  }

  const cribTitle = cr.crib_owner === "player" ? "Your Crib" : "Computer's Crib";
  sections.push({
    title: cribTitle,
    cards: cr.crib,
    score: cr.crib_score,
    combos: cr.crib_combos,
    comboResults: cr.crib_combo_results,
  });

  sections.forEach(sec => {
    view.appendChild(buildSummarySection(sec, s.starter));
  });
}

function buildSummarySection({ title, cards, score, combos, comboResults }, starter) {
  const section = document.createElement("div");
  section.className = "counting-hand-section";

  // Header
  const header = document.createElement("div");
  header.className = "counting-section-header";
  header.innerHTML =
    `<span class="counting-title">${title}</span>` +
    `<span class="counting-score">${score} pt${score !== 1 ? "s" : ""}</span>`;
  section.appendChild(header);

  // Cards row: hand + separator + starter
  const cardsRow = document.createElement("div");
  cardsRow.className = "counting-cards-row";
  (cards || []).forEach(card => cardsRow.appendChild(makeCard(card)));
  if (starter) {
    const sep = document.createElement("span");
    sep.className = "starter-sep";
    sep.textContent = "+";
    cardsRow.appendChild(sep);
    cardsRow.appendChild(makeCard(starter, { isStarter: true }));
  }
  section.appendChild(cardsRow);

  // Combinations list
  const combosDiv = document.createElement("div");
  combosDiv.className = "counting-combos";
  let hasAny = false;

  if (comboResults) {
    // Player's hand/crib — show claimed (✓) and missed (✗)
    comboResults.forEach(combo => {
      const typeLabels = {
        fifteen: `Fifteen`,
        pair: "Pair",
        run: `Run of ${combo.cards.length}`,
        flush: "Flush",
        nobs: "Nobs (Jack matches starter)",
      };
      const label = typeLabels[combo.type] || combo.type;
      const row = makeComboRow(label, combo.cards, combo.points);
      // Apply claimed/missed class to the label span
      const labelEl = row.querySelector(".combo-label");
      if (labelEl) {
        labelEl.classList.add(combo.claimed ? "combo-claimed" : "combo-missed");
      }
      combosDiv.appendChild(row);
      hasAny = true;
    });
  } else if (combos) {
    // Computer's hand/crib — show all combos normally
    (combos.fifteens || []).forEach((comboCards, i) => {
      combosDiv.appendChild(makeComboRow(`Fifteen ${i + 1}`, comboCards, 2));
      hasAny = true;
    });
    (combos.pairs || []).forEach(comboCards => {
      combosDiv.appendChild(makeComboRow("Pair", comboCards, 2));
      hasAny = true;
    });
    (combos.runs || []).forEach(comboCards => {
      const len = comboCards.length;
      combosDiv.appendChild(makeComboRow(`Run of ${len}`, comboCards, len));
      hasAny = true;
    });
    if (combos.flush) {
      const pts = combos.flush.length;
      combosDiv.appendChild(makeComboRow("Flush", combos.flush, pts));
      hasAny = true;
    }
    if (combos.nobs) {
      combosDiv.appendChild(makeComboRow("Nobs (Jack matches starter)", combos.nobs, 1));
      hasAny = true;
    }
  }

  if (!hasAny) {
    const row = document.createElement("div");
    row.className = "combo-row no-score";
    row.textContent = "(no score)";
    combosDiv.appendChild(row);
  }

  section.appendChild(combosDiv);
  return section;
}

function makeComboRow(label, cards, pts) {
  const row = document.createElement("div");
  row.className = "combo-row";

  const labelEl = document.createElement("span");
  labelEl.className = "combo-label";
  labelEl.textContent = `${label} (+${pts}): `;
  row.appendChild(labelEl);

  const cardsEl = document.createElement("span");
  cardsEl.className = "combo-cards-inline";
  (cards || []).forEach(card => {
    const symbol = SUIT_SYMBOLS[card.suit] || card.suit;
    const colorClass = RED_SUITS.has(card.suit) ? "red" : "black";
    const span = document.createElement("span");
    span.className = `mini-card ${colorClass}`;
    span.textContent = `${card.rank}${symbol}`;
    cardsEl.appendChild(span);
  });
  row.appendChild(cardsEl);

  return row;
}

// ── Game log ──────────────────────────────────────────────────
function appendNewLogEntries(messages) {
  const newEntries = messages.slice(logLength);
  newEntries.forEach(msg => appendLogEntry(msg));
  logLength = messages.length;
}

function appendLogEntry(msg) {
  const list = document.getElementById("log-list");
  const li = document.createElement("li");
  li.className = msg.type || "info";
  li.textContent = msg.text;
  list.appendChild(li);
  list.scrollTop = list.scrollHeight;
  while (list.children.length > 80) list.removeChild(list.firstChild);
}

// ── Start overlay ─────────────────────────────────────────────
function updateStartOverlay(s) {
  document.getElementById("start-overlay").style.display =
    s.phase === "start" ? "flex" : "none";
}

// ── Button wiring ─────────────────────────────────────────────
document.getElementById("btn-start").addEventListener("click", () => {
  sendAction("new_game");
});
document.getElementById("btn-new-game").addEventListener("click", () => {
  selectedIndices = [];
  countingSelected = [];
  logLength = 0;
  prevPlayPileLength = 0;
  document.getElementById("log-list").innerHTML = "";
  sendAction("new_game");
});
document.getElementById("btn-discard").addEventListener("click", () => {
  if (selectedIndices.length !== 2) return;
  const indices = [...selectedIndices];
  selectedIndices = [];
  sendAction("discard", indices);
});
document.getElementById("btn-cut").addEventListener("click", () => sendAction("cut"));
document.getElementById("btn-go").addEventListener("click", () => sendAction("go"));
document.getElementById("btn-next-round").addEventListener("click", () => {
  countingSelected = [];
  prevPlayPileLength = 0;
  sendAction("next_round");
});

// ── Init ─────────────────────────────────────────────────────
window.addEventListener("DOMContentLoaded", fetchState);
