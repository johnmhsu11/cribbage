"""
game_engine.py - Pure cribbage game state machine, no I/O.
All state is JSON-serializable via get_state().
"""

import random
from itertools import combinations
from typing import Optional

from cribbage import (
    Card, Deck,
    score_hand, score_pegging_play,
)

WINNING_SCORE = 121


def _card_to_dict(card: Card, hidden: bool = False) -> dict:
    if hidden:
        return {"rank": "?", "suit": "?", "value": 0, "hidden": True}
    return {
        "rank": card.rank,
        "suit": card.suit,
        "value": card.value,
        "hidden": False,
    }


class GameEngine:
    """
    State machine for a single Human-vs-Computer cribbage game.
    Phases: start → discard → cut → pegging
            → counting_player_hand [→ counting_player_crib]
            → round_over → (loop / game_over)
    """

    def __init__(self):
        self._reset_all()

    # ──────────────────────────────────────────────────────────
    # Public API
    # ──────────────────────────────────────────────────────────

    def handle_action(self, action: str, data=None) -> dict:
        handlers = {
            "new_game":      self._action_new_game,
            "discard":       self._action_discard,
            "cut":           self._action_cut,
            "play":          self._action_play,
            "go":            self._action_go,
            "computer_turn": self._action_computer_turn,
            "score_combo":   self._action_score_combo,
            "done_counting": self._action_done_counting,
            "next_round":    self._action_next_round,
        }
        if action not in handlers:
            raise ValueError(f"Unknown action: {action!r}")
        handlers[action](data)
        return self.get_state()

    def get_state(self) -> dict:
        in_reveal = self.phase in (
            "round_over", "game_over",
            "counting_player_hand", "counting_player_crib",
        )

        p_can_play = (
            bool(self._playable_cards("player"))
            if self.phase == "pegging" and self.pegging_turn == "player"
            else False
        )

        valid_actions = []
        if self.phase == "start":
            valid_actions = ["new_game"]
        elif self.phase == "discard":
            valid_actions = ["discard"]
        elif self.phase == "cut":
            valid_actions = ["cut"]
        elif self.phase == "pegging" and self.pegging_turn == "player":
            valid_actions = ["play"] if p_can_play else ["go"]
        elif self.phase == "pegging" and self.pegging_turn == "computer":
            valid_actions = ["computer_turn"]
        elif self.phase in ("counting_player_hand", "counting_player_crib"):
            valid_actions = ["score_combo", "done_counting"]
        elif self.phase == "round_over":
            valid_actions = ["next_round"]
        elif self.phase == "game_over":
            valid_actions = ["new_game"]

        state = {
            "phase": self.phase,
            "round_num": self.round_num,
            "dealer": self.dealer,
            "crib_owner": self.dealer,
            "player_score": self.player_score,
            "computer_score": self.computer_score,
            "winner": self.winner,
            # Hands
            "player_hand": [_card_to_dict(c) for c in self.player_hand],
            "computer_hand": (
                [_card_to_dict(c) for c in self.computer_hand]
                if in_reveal
                else [_card_to_dict(c, hidden=True) for c in self.computer_hand]
            ),
            "computer_hand_revealed": in_reveal,
            "crib": (
                [_card_to_dict(c) for c in self.crib]
                if in_reveal
                else []
            ),
            "crib_revealed": in_reveal,
            "starter": _card_to_dict(self.starter) if self.starter else None,
            # Pegging
            "play_pile": [_card_to_dict(c) for c in self.play_pile],
            "all_played_player": [_card_to_dict(c) for c in self.all_played_player],
            "all_played_computer": [_card_to_dict(c) for c in self.all_played_computer],
            "count": self.count,
            "pegging_turn": self.pegging_turn,
            "player_said_go": self.player_said_go,
            "computer_said_go": self.computer_said_go,
            "player_can_play": p_can_play,
            # Counting results (populated in round_over)
            "counting_results": self.counting_results,
            # UI helpers
            "valid_actions": valid_actions,
            "messages": self.messages[-60:],
        }

        # Interactive counting fields
        if self.phase in ("counting_player_hand", "counting_player_crib"):
            state["interactive_hand"] = self.interactive_hand
            state["pending_combos"] = self.pending_combos
            state["interactive_score"] = self.interactive_score
            state["interactive_what"] = self.interactive_what

        return state

    # ──────────────────────────────────────────────────────────
    # Action handlers
    # ──────────────────────────────────────────────────────────

    def _action_new_game(self, _data):
        self._reset_all()
        self.round_num = 1
        self.dealer = random.choice(["player", "computer"])
        self._deal_and_computer_discard()
        self.phase = "discard"
        whose = "You are" if self.dealer == "player" else "Computer is"
        self._add_message(
            f"New game! {whose} the dealer. Discard 2 cards to the crib.", "phase"
        )

    def _action_discard(self, data):
        if self.phase != "discard":
            raise ValueError("Not in discard phase")
        if not isinstance(data, list) or len(data) != 2:
            raise ValueError("Provide exactly 2 card indices")
        idx = list(data)
        if idx[0] == idx[1]:
            raise ValueError("Choose 2 different cards")
        if not all(0 <= i < len(self.player_hand) for i in idx):
            raise ValueError(f"Indices out of range (hand size {len(self.player_hand)})")

        discards = [self.player_hand[i] for i in sorted(idx, reverse=True)]
        for i in sorted(idx, reverse=True):
            self.player_hand.pop(i)
        self.crib.extend(discards)
        self._add_message(
            f"You discarded {discards[0]} and {discards[1]} to the crib.", "action"
        )

        comp_keep, comp_discard = self._computer_discard(
            self.computer_hand, self.dealer == "computer"
        )
        self.computer_hand = comp_keep
        self.crib.extend(comp_discard)
        self._add_message("Computer discarded 2 cards.", "info")

        self.phase = "cut"
        self._add_message("Cut the deck to reveal the starter card.", "phase")

    def _action_cut(self, _data):
        if self.phase != "cut":
            raise ValueError("Not in cut phase")
        self.starter = self.deck.cut()
        self._add_message(f"Starter card: {self.starter}", "info")

        # Nibs: dealer gets 2 pts if starter is a Jack
        if self.starter.rank == "J":
            self._add_message("Nibs! Dealer gets 2 points for a Jack starter.", "info")
            self._add_score(self.dealer, 2, "Nibs")
            if self.phase == "game_over":
                return

        # Save original hands before pegging empties them
        self._player_hand_orig = list(self.player_hand)
        self._computer_hand_orig = list(self.computer_hand)

        # Non-dealer leads pegging
        self.pegging_turn = "computer" if self.dealer == "player" else "player"
        self._reset_pegging_sequence()
        self.all_played_player = []
        self.all_played_computer = []
        self.phase = "pegging"

        who_leads = "Computer leads" if self.pegging_turn == "computer" else "You lead"
        self._add_message(f"Pegging begins. {who_leads} the first play.", "phase")
        # Client will call computer_turn if pegging_turn == "computer"

    def _action_play(self, data):
        if self.phase != "pegging":
            raise ValueError("Not in pegging phase")
        if self.pegging_turn != "player":
            raise ValueError("Not player's turn")

        try:
            idx = int(data)
        except (TypeError, ValueError):
            raise ValueError("data must be an integer card index")

        if not (0 <= idx < len(self.player_hand)):
            raise ValueError(f"Index {idx} out of range")

        card = self.player_hand[idx]
        if card.value + self.count > 31:
            raise ValueError(f"Card {card} would exceed 31 (count is {self.count})")

        self.player_hand.pop(idx)
        self.all_played_player.append(card)
        self.play_pile.append(card)
        self.count += card.value
        self.last_played_by = "player"
        self._add_message(f"You play {card}. Count: {self.count}", "action")

        pts, bd = score_pegging_play(self.play_pile)
        for line in bd:
            self._add_message(f"  {line}", "score")
        if pts:
            self._add_score("player", pts, "Pegging")
            if self.phase == "game_over":
                return

        self.pegging_turn = "computer"

        if self.count == 31:
            self._add_message("Thirty-one!", "info")
            self._reset_pegging_sequence()
            if not self.player_hand and not self.computer_hand:
                self._transition_to_counting()
                return
            # Computer leads new sequence (client will call computer_turn)

    def _action_go(self, _data):
        if self.phase != "pegging":
            raise ValueError("Not in pegging phase")
        if self.pegging_turn != "player":
            raise ValueError("Not player's turn")
        if self._playable_cards("player"):
            raise ValueError("You have a playable card — you must play, not go")

        self.player_said_go = True
        self._add_message("You say 'Go'.", "info")
        self.pegging_turn = "computer"
        # Client will call computer_turn

    def _action_computer_turn(self, _data):
        """
        Advance pegging by one computer step (one card played, or one Go/sequence-end).
        Called by the client with a delay for animation purposes.
        """
        if self.phase != "pegging":
            raise ValueError("Not in pegging phase")
        if self.pegging_turn != "computer":
            raise ValueError("Not computer's turn")

        while True:
            p_can = self._playable_cards("player")
            c_can = self._playable_cards("computer")

            # Neither can play → end of sequence
            if not p_can and not c_can:
                last_player = self.last_played_by  # save before reset clears it
                if last_player and self.count != 31:
                    self._add_message(
                        f"Go! {'You get' if last_player == 'player' else 'Computer gets'} 1 point.",
                        "info",
                    )
                    self._add_score(last_player, 1, "Last card (Go)")
                    if self.phase == "game_over":
                        return

                self._reset_pegging_sequence()

                if not self.player_hand and not self.computer_hand:
                    self._transition_to_counting()
                    return

                # Person who played last leads next (other player leads new sequence)
                self.pegging_turn = (
                    "computer" if last_player == "player" else "player"
                )
                if self.pegging_turn == "player":
                    return  # player leads new sequence
                # Computer leads new sequence — loop to play one card
                continue

            # Computer's turn
            if self.pegging_turn == "computer":
                if not c_can:
                    # Computer says Go
                    if not self.computer_said_go:
                        self.computer_said_go = True
                        self._add_message(f"Computer says 'Go'. (count: {self.count})", "info")
                    self.pegging_turn = "player"
                    if self._playable_cards("player"):
                        return  # player can play
                    # Player also can't play → loop to handle neither-can-play
                    continue

                # Computer plays ONE card — stop after this for animation
                card = self._computer_peg(c_can)
                self.computer_hand.remove(card)
                self.all_played_computer.append(card)
                self.play_pile.append(card)
                self.count += card.value
                self.last_played_by = "computer"
                self._add_message(f"Computer plays {card}. Count: {self.count}", "action")

                pts, bd = score_pegging_play(self.play_pile)
                for line in bd:
                    self._add_message(f"  {line}", "score")
                if pts:
                    self._add_score("computer", pts, "Pegging")
                    if self.phase == "game_over":
                        return

                if self.count == 31:
                    self._add_message("Thirty-one!", "info")
                    self._reset_pegging_sequence()
                    if not self.player_hand and not self.computer_hand:
                        self._transition_to_counting()
                        return
                    self.pegging_turn = "player"
                    return  # ONE card played — stop here

                self.pegging_turn = "player"
                return  # ONE card played — stop here

            # pegging_turn == "player" — shouldn't reach here, just guard
            return

    def _action_score_combo(self, data):
        """Player claims a scoring combination by selecting its cards."""
        if self.phase not in ("counting_player_hand", "counting_player_crib"):
            raise ValueError("Not in counting phase")
        if not isinstance(data, list) or len(data) < 1:
            raise ValueError("Provide at least 1 card")

        selected_key = frozenset((c["rank"], c["suit"]) for c in data)

        for combo in self.pending_combos:
            if combo["claimed"]:
                continue
            combo_key = frozenset((c["rank"], c["suit"]) for c in combo["cards"])
            if combo_key == selected_key:
                combo["claimed"] = True
                self.interactive_score += combo["points"]
                type_labels = {
                    "fifteen": "Fifteen",
                    "pair": "Pair",
                    "run": f"Run of {len(combo['cards'])}",
                    "flush": "Flush",
                    "nobs": "Nobs",
                }
                label = type_labels.get(combo["type"], combo["type"].title())
                self._add_score("player", combo["points"], label)
                return

        raise ValueError("Not a valid unclaimed scoring combination")

    def _action_done_counting(self, _data):
        """Player signals they are done selecting combinations for this hand/crib."""
        if self.phase not in ("counting_player_hand", "counting_player_crib"):
            raise ValueError("Not in counting phase")

        # Log any unclaimed (missed) combos
        unclaimed = [c for c in self.pending_combos if not c["claimed"]]
        if unclaimed:
            missed_pts = sum(c["points"] for c in unclaimed)
            n = len(unclaimed)
            self._add_message(
                f"You missed {n} combination{'s' if n != 1 else ''} "
                f"worth {missed_pts} point{'s' if missed_pts != 1 else ''}.",
                "info",
            )

        # Save claimed status for summary display
        self._counting_claimed[self.interactive_what] = list(self.pending_combos)

        if self.interactive_what == "player_hand":
            if self.dealer == "player":
                # Player is dealer → count the crib next
                self._setup_interactive_counting("player_crib")
            else:
                # Player is non-dealer → auto-score computer's hand and crib
                self._auto_score_computer_hand_and_crib()

        elif self.interactive_what == "player_crib":
            # Done counting crib → finalize round
            self._finalize_counting_results()
            if self.phase != "game_over":
                self.phase = "round_over"

    def _action_next_round(self, _data):
        if self.phase != "round_over":
            raise ValueError("Not in round_over phase")
        self.dealer = "computer" if self.dealer == "player" else "player"
        self.round_num += 1
        self._deal_and_computer_discard()
        self.phase = "discard"
        whose = "You are" if self.dealer == "player" else "Computer is"
        self._add_message(
            f"Round {self.round_num}. {whose} the dealer. Discard 2 cards.", "phase"
        )

    # ──────────────────────────────────────────────────────────
    # Pegging engine
    # ──────────────────────────────────────────────────────────

    def _reset_pegging_sequence(self):
        self.play_pile = []
        self.count = 0
        self.player_said_go = False
        self.computer_said_go = False
        self.last_played_by = None

    def _playable_cards(self, who: str) -> list:
        hand = self.player_hand if who == "player" else self.computer_hand
        return [c for c in hand if c.value + self.count <= 31]

    # ──────────────────────────────────────────────────────────
    # Counting
    # ──────────────────────────────────────────────────────────

    def _transition_to_counting(self):
        """Begin the counting phase. Non-dealer always counts first."""
        self._add_message("Pegging complete. Counting hands.", "phase")
        non_dealer = "computer" if self.dealer == "player" else "player"

        if non_dealer == "player":
            # Player counts first (non-dealer rule)
            self._setup_interactive_counting("player_hand")
        else:
            # Computer is non-dealer → auto-score computer's hand first
            c_score, c_bd = score_hand(self._computer_hand_orig, self.starter)
            self._show_hand_score("Computer's hand", c_score, c_bd)
            self._add_score("computer", c_score, "Hand")
            if self.phase == "game_over":
                self._finalize_counting_results()
                return
            # Then player counts their hand
            self._setup_interactive_counting("player_hand")

    def _setup_interactive_counting(self, what: str):
        """Set up the interactive counting phase for the player's hand or crib."""
        if what == "player_hand":
            hand = self._player_hand_orig
            is_crib = False
        else:  # "player_crib"
            hand = self.crib
            is_crib = True

        combos_dict = self._get_hand_combinations(hand, self.starter, is_crib=is_crib)

        pending = []
        combo_id = 0
        for cards in combos_dict["fifteens"]:
            pending.append({"id": combo_id, "cards": cards, "type": "fifteen", "points": 2, "claimed": False})
            combo_id += 1
        for cards in combos_dict["pairs"]:
            pending.append({"id": combo_id, "cards": cards, "type": "pair", "points": 2, "claimed": False})
            combo_id += 1
        for cards in combos_dict["runs"]:
            pending.append({"id": combo_id, "cards": cards, "type": "run", "points": len(cards), "claimed": False})
            combo_id += 1
        if combos_dict["flush"]:
            cards = combos_dict["flush"]
            pending.append({"id": combo_id, "cards": cards, "type": "flush", "points": len(cards), "claimed": False})
            combo_id += 1
        if combos_dict["nobs"]:
            cards = combos_dict["nobs"]
            pending.append({"id": combo_id, "cards": cards, "type": "nobs", "points": 1, "claimed": False})
            combo_id += 1

        self.pending_combos = pending

        # interactive_hand: hand cards + starter (5 total, starter last)
        hand_dicts = [_card_to_dict(c) for c in hand]
        starter_dict = _card_to_dict(self.starter) if self.starter else None
        self.interactive_hand = hand_dicts + ([starter_dict] if starter_dict else [])

        self.interactive_score = 0
        self.interactive_what = what
        self.phase = "counting_player_hand" if what == "player_hand" else "counting_player_crib"

        what_label = "your hand" if what == "player_hand" else "your crib"
        total_pts, _ = score_hand(hand, self.starter, is_crib=is_crib)
        self._add_message(
            f"Count {what_label} — select cards to score each combination. "
            f"(Max: {total_pts} pt{'s' if total_pts != 1 else ''})",
            "phase",
        )

    def _auto_score_computer_hand_and_crib(self):
        """Auto-score computer's hand and crib (called when player is non-dealer)."""
        c_score, c_bd = score_hand(self._computer_hand_orig, self.starter)
        self._show_hand_score("Computer's hand", c_score, c_bd)
        self._add_score("computer", c_score, "Hand")
        if self.phase == "game_over":
            self._finalize_counting_results()
            return

        crib_score, crib_bd = score_hand(self.crib, self.starter, is_crib=True)
        crib_label = "Your crib" if self.dealer == "player" else "Computer's crib"
        self._show_hand_score(crib_label, crib_score, crib_bd)
        self._add_score(self.dealer, crib_score, "Crib")

        self._finalize_counting_results()
        if self.phase != "game_over":
            self.phase = "round_over"

    def _show_hand_score(self, label: str, score: int, bd: list):
        self._add_message(f"{label}: {score} point{'s' if score != 1 else ''}", "info")
        for line in bd:
            self._add_message(f"  {line}", "info")
        if not bd:
            self._add_message("  (no score)", "info")

    def _finalize_counting_results(self):
        """Build the counting_results dict for the round-over summary display."""
        p_score, _ = score_hand(self._player_hand_orig, self.starter)
        c_score, _ = score_hand(self._computer_hand_orig, self.starter)
        crib_score, _ = score_hand(self.crib, self.starter, is_crib=True)

        self.counting_results = {
            "player_hand": [_card_to_dict(c) for c in self._player_hand_orig],
            "player_hand_score": p_score,
            "player_hand_combos": self._get_hand_combinations(
                self._player_hand_orig, self.starter
            ),
            "player_hand_combo_results": self._counting_claimed.get("player_hand"),
            "computer_hand": [_card_to_dict(c) for c in self._computer_hand_orig],
            "computer_hand_score": c_score,
            "computer_hand_combos": self._get_hand_combinations(
                self._computer_hand_orig, self.starter
            ),
            "computer_hand_combo_results": None,
            "crib": [_card_to_dict(c) for c in self.crib],
            "crib_score": crib_score,
            "crib_combos": self._get_hand_combinations(
                self.crib, self.starter, is_crib=True
            ),
            "crib_combo_results": self._counting_claimed.get("player_crib"),
            "crib_owner": self.dealer,
        }

    @staticmethod
    def _get_hand_combinations(hand: list, starter, is_crib: bool = False) -> dict:
        """
        Returns detailed combination info for each scoring category so the
        frontend can display exactly which cards form each scoring combination.
        """
        all_cards = hand + ([starter] if starter else [])
        result: dict = {
            "fifteens": [],
            "pairs": [],
            "runs": [],
            "flush": None,
            "nobs": None,
        }

        # Fifteens: every combination of 2+ cards that sums to 15
        for r in range(2, len(all_cards) + 1):
            for combo in combinations(all_cards, r):
                if sum(c.value for c in combo) == 15:
                    result["fifteens"].append([_card_to_dict(c) for c in combo])

        # Pairs: every pair of cards with the same rank
        for c1, c2 in combinations(all_cards, 2):
            if c1.rank == c2.rank:
                result["pairs"].append([_card_to_dict(c1), _card_to_dict(c2)])

        # Runs: longest run(s) only (mirrors score_runs logic)
        n = len(all_cards)
        found_length = 0
        counted: set = set()
        for length in range(n, 2, -1):
            if found_length > 0 and length < found_length:
                break
            for combo in combinations(range(n), length):
                subset = [all_cards[i] for i in combo]
                orders = sorted(c.order for c in subset)
                key = tuple(orders)
                if key not in counted and orders == list(
                    range(orders[0], orders[0] + length)
                ):
                    result["runs"].append([_card_to_dict(c) for c in subset])
                    counted.add(key)
                    found_length = length

        # Flush: all 4 hand cards share a suit (+ starter for 5-card flush)
        if len(set(c.suit for c in hand)) == 1:
            suit = hand[0].suit
            if starter and starter.suit == suit:
                result["flush"] = [_card_to_dict(c) for c in all_cards]
            elif not is_crib:
                result["flush"] = [_card_to_dict(c) for c in hand]

        # Nobs: Jack in hand matching starter suit
        if starter:
            for card in hand:
                if card.rank == "J" and card.suit == starter.suit:
                    result["nobs"] = [_card_to_dict(card)]
                    break

        return result

    # ──────────────────────────────────────────────────────────
    # Computer AI (ported from cribbage.py, I/O stripped)
    # ──────────────────────────────────────────────────────────

    def _computer_discard(self, hand: list, has_crib: bool) -> tuple:
        best_score = -999
        best_keep = None
        best_discard = None

        for keep_idx in combinations(range(len(hand)), 4):
            discard_idx = [i for i in range(len(hand)) if i not in keep_idx]
            keep = [hand[i] for i in keep_idx]
            discard = [hand[i] for i in discard_idx]

            hand_score, _ = score_hand(keep, None)

            crib_bonus = 0
            if has_crib:
                crib_score, _ = score_hand(discard, None)
                crib_bonus = crib_score * 0.5
            else:
                penalty = sum(2 for c in discard if c.rank == "5")
                penalty += sum(
                    1
                    for c1, c2 in combinations(discard, 2)
                    if c1.rank == c2.rank
                )
                crib_bonus = -penalty

            total = hand_score + crib_bonus
            if total > best_score:
                best_score = total
                best_keep = keep
                best_discard = discard

        return best_keep, best_discard

    def _computer_peg(self, playable: list) -> Card:
        best_card = playable[0]
        best_pts = float("-inf")

        for card in playable:
            test_pile = self.play_pile + [card]
            pts, _ = score_pegging_play(test_pile)
            score = pts * 100 - card.value
            if score > best_pts:
                best_pts = score
                best_card = card

        return best_card

    # ──────────────────────────────────────────────────────────
    # Helpers
    # ──────────────────────────────────────────────────────────

    def _deal_and_computer_discard(self):
        """Deal 6 cards to each player and run the computer's silent discard."""
        self.deck = Deck()
        self.crib = []
        self.starter = None
        self.counting_results = {}
        self._player_hand_orig = []
        self._computer_hand_orig = []
        self._reset_pegging_sequence()
        self.all_played_player = []
        self.all_played_computer = []
        self.pegging_turn = None
        self.pending_combos = []
        self.interactive_hand = []
        self.interactive_score = 0
        self.interactive_what = None
        self._counting_claimed = {}

        if self.dealer == "player":
            self.player_hand = self.deck.deal(6)
            self.computer_hand = self.deck.deal(6)
        else:
            self.computer_hand = self.deck.deal(6)
            self.player_hand = self.deck.deal(6)

    def _add_score(self, who: str, points: int, reason: str = ""):
        if points == 0:
            return
        if who == "player":
            self.player_score += points
            label = "You"
            total = self.player_score
        else:
            self.computer_score += points
            label = "Computer"
            total = self.computer_score

        self._add_message(
            f"{label} score {points} pt{'s' if points != 1 else ''} ({reason}) → {total}/121",
            "score",
            points=points,
        )

        if self.player_score >= WINNING_SCORE:
            self.winner = "player"
            self.phase = "game_over"
            self._add_message("*** YOU WIN! Congratulations! ***", "winner")
        elif self.computer_score >= WINNING_SCORE:
            self.winner = "computer"
            self.phase = "game_over"
            self._add_message("Computer wins. Better luck next time!", "winner")

    def _add_message(self, text: str, msg_type: str = "info", points: int = None):
        entry = {"text": text, "type": msg_type}
        if points is not None:
            entry["points"] = points
        self.messages.append(entry)

    def _reset_all(self):
        self.phase = "start"
        self.round_num = 0
        self.dealer = None
        self.player_score = 0
        self.computer_score = 0
        self.winner = None
        self.deck = None
        self.player_hand = []
        self.computer_hand = []
        self.crib = []
        self.starter = None
        self.play_pile = []
        self.all_played_player = []
        self.all_played_computer = []
        self.count = 0
        self.pegging_turn = None
        self.player_said_go = False
        self.computer_said_go = False
        self.last_played_by = None
        self.counting_results = {}
        self.messages = []
        self._player_hand_orig = []
        self._computer_hand_orig = []
        self.pending_combos = []
        self.interactive_hand = []
        self.interactive_score = 0
        self.interactive_what = None
        self._counting_claimed = {}
