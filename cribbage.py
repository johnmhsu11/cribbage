#!/usr/bin/env python3
"""
Cribbage - A command-line cribbage game (Human vs Computer)
First player to 121 points wins.
"""

import sys
import random
from itertools import combinations
from typing import Optional

# Ensure Unicode output works on Windows terminals
if sys.platform == 'win32':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass

# ─────────────────────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────────────────────

SUITS = ['C', 'D', 'H', 'S']   # Clubs, Diamonds, Hearts, Spades
RANKS = ['A', '2', '3', '4', '5', '6', '7', '8', '9', '10', 'J', 'Q', 'K']
RANK_VALUES = {
    'A': 1, '2': 2, '3': 3, '4': 4, '5': 5,
    '6': 6, '7': 7, '8': 8, '9': 9, '10': 10,
    'J': 10, 'Q': 10, 'K': 10
}
RANK_ORDER = {r: i for i, r in enumerate(RANKS)}  # A=0, 2=1, ... K=12


# ─────────────────────────────────────────────────────────────
# Card & Deck
# ─────────────────────────────────────────────────────────────

class Card:
    def __init__(self, rank: str, suit: str):
        self.rank = rank
        self.suit = suit
        self.value = RANK_VALUES[rank]
        self.order = RANK_ORDER[rank]

    def __str__(self):
        return f"{self.rank}{self.suit}"

    def __repr__(self):
        return str(self)

    def __eq__(self, other):
        return isinstance(other, Card) and self.rank == other.rank and self.suit == other.suit

    def __hash__(self):
        return hash((self.rank, self.suit))


class Deck:
    def __init__(self):
        self.cards = [Card(r, s) for s in SUITS for r in RANKS]
        random.shuffle(self.cards)

    def deal(self, n: int) -> list:
        cards = self.cards[:n]
        self.cards = self.cards[n:]
        return cards

    def cut(self) -> 'Card':
        idx = random.randint(len(self.cards) // 4, 3 * len(self.cards) // 4)
        card = self.cards.pop(idx)
        return card


# ─────────────────────────────────────────────────────────────
# Scoring Functions
# ─────────────────────────────────────────────────────────────

def score_fifteens(cards: list) -> int:
    """2 points for every combination of cards summing to 15."""
    points = 0
    for r in range(2, len(cards) + 1):
        for combo in combinations(cards, r):
            if sum(c.value for c in combo) == 15:
                points += 2
    return points


def score_pairs(cards: list) -> int:
    """2 points per pair (6 for three-of-a-kind, 12 for four-of-a-kind)."""
    points = 0
    for c1, c2 in combinations(cards, 2):
        if c1.rank == c2.rank:
            points += 2
    return points


def score_runs(cards: list) -> int:
    """1 point per card in longest run(s) of 3+."""
    n = len(cards)
    for length in range(n, 2, -1):
        run_points = 0
        counted = set()
        for combo in combinations(range(n), length):
            subset = [cards[i] for i in combo]
            orders = sorted(c.order for c in subset)
            key = tuple(orders)
            if key not in counted and orders == list(range(orders[0], orders[0] + length)):
                run_points += length
                counted.add(key)
        if run_points > 0:
            return run_points
    return 0


def score_flush(hand: list, starter: Optional['Card'], is_crib: bool) -> int:
    """
    4 points if all 4 hand cards share a suit.
    5 points if starter also matches.
    Crib requires all 5 to match (no 4-card flush).
    """
    if len(set(c.suit for c in hand)) == 1:
        suit = hand[0].suit
        if starter and starter.suit == suit:
            return 5
        elif not is_crib:
            return 4
    return 0


def score_nobs(hand: list, starter: Optional['Card']) -> int:
    """1 point for a Jack in hand matching the starter's suit."""
    if starter is None:
        return 0
    for card in hand:
        if card.rank == 'J' and card.suit == starter.suit:
            return 1
    return 0


def score_hand(hand: list, starter: Optional['Card'], is_crib: bool = False) -> tuple:
    """
    Score a cribbage hand (4 cards + optional starter).
    Returns (total_points, list_of_descriptions).
    """
    all_cards = hand + ([starter] if starter else [])
    breakdown = []
    total = 0

    fifteens = score_fifteens(all_cards)
    if fifteens:
        count = fifteens // 2
        breakdown.append(f"Fifteens ({count}x2 = {fifteens})")
        total += fifteens

    pairs = score_pairs(all_cards)
    if pairs:
        count = pairs // 2
        breakdown.append(f"Pairs ({count} pair{'s' if count > 1 else ''} = {pairs})")
        total += pairs

    runs = score_runs(all_cards)
    if runs:
        breakdown.append(f"Runs: {runs}")
        total += runs

    flush = score_flush(hand, starter, is_crib)
    if flush:
        breakdown.append(f"Flush: {flush}")
        total += flush

    nobs = score_nobs(hand, starter)
    if nobs:
        breakdown.append(f"Nobs (J matches starter suit): 1")
        total += nobs

    return total, breakdown


def score_pegging_play(play_pile: list) -> tuple:
    """
    Score points for the most recently played card in the pegging pile.
    Returns (points, list_of_descriptions).
    """
    if not play_pile:
        return 0, []

    total = 0
    breakdown = []
    current_sum = sum(c.value for c in play_pile)

    # Fifteen or thirty-one
    if current_sum == 15:
        total += 2
        breakdown.append("Fifteen: 2")
    elif current_sum == 31:
        total += 2
        breakdown.append("Thirty-one: 2")

    # Pairs: count matching ranks from end of pile
    if len(play_pile) >= 2:
        last_rank = play_pile[-1].rank
        pair_count = sum(1 for c in reversed(play_pile) if c.rank == last_rank)
        # Only count consecutive from the end
        streak = 0
        for c in reversed(play_pile):
            if c.rank == last_rank:
                streak += 1
            else:
                break
        if streak == 2:
            total += 2
            breakdown.append("Pair: 2")
        elif streak == 3:
            total += 6
            breakdown.append("Three of a kind: 6")
        elif streak == 4:
            total += 12
            breakdown.append("Four of a kind: 12")

    # Runs: longest run at the tail of the play pile
    if len(play_pile) >= 3:
        for length in range(len(play_pile), 2, -1):
            recent = play_pile[-length:]
            orders = sorted(c.order for c in recent)
            if orders == list(range(orders[0], orders[0] + length)):
                total += length
                breakdown.append(f"Run of {length}: {length}")
                break

    return total, breakdown


# ─────────────────────────────────────────────────────────────
# Game
# ─────────────────────────────────────────────────────────────

class CribbageGame:
    WINNING_SCORE = 121

    def __init__(self):
        self.player_score = 0
        self.computer_score = 0
        self.dealer = random.choice(['player', 'computer'])
        self.game_over = False
        self.winner = None

    # ── Display helpers ──────────────────────────────────────

    def display_scores(self):
        print(f"\n{'='*52}")
        print(f"  You:      {self.player_score:3d}/121  {self._score_bar(self.player_score)}")
        print(f"  Computer: {self.computer_score:3d}/121  {self._score_bar(self.computer_score)}")
        print(f"{'='*52}")

    def _score_bar(self, score: int) -> str:
        filled = min(int(score / 121 * 24), 24)
        return f"[{'#'*filled}{'.'*(24-filled)}]"

    def _add_score(self, player: str, points: int, reason: str = "") -> bool:
        """Add points and check for win. Returns True if game is over."""
        if points == 0:
            return False
        if player == 'player':
            self.player_score += points
            who = "You"
            new_total = self.player_score
        else:
            self.computer_score += points
            who = "Computer"
            new_total = self.computer_score

        label = f" ({reason})" if reason else ""
        print(f"    >> {who} score {points} pt{'s' if points != 1 else ''}{label}  [{new_total}]")

        if self.player_score >= self.WINNING_SCORE:
            self.game_over = True
            self.winner = 'player'
        elif self.computer_score >= self.WINNING_SCORE:
            self.game_over = True
            self.winner = 'computer'

        return self.game_over

    def _show_hand(self, label: str, hand: list, starter: Optional[Card] = None):
        cards_str = "  ".join(str(c) for c in hand)
        if starter:
            print(f"  {label}: {cards_str}  + starter {starter}")
        else:
            print(f"  {label}: {cards_str}")

    def _print_score_breakdown(self, breakdown: list, total: int):
        if breakdown:
            for line in breakdown:
                print(f"      {line}")
        else:
            print(f"      (no score)")
        print(f"      Total: {total} point{'s' if total != 1 else ''}")

    # ── Discard phase ────────────────────────────────────────

    def _player_discard(self, hand: list) -> tuple:
        """Prompt player to choose 2 cards to discard. Returns (kept, discarded)."""
        while True:
            print(f"\n  Your hand: ", end="")
            for i, card in enumerate(hand):
                print(f"[{i+1}]{card}", end="  ")
            print()

            raw = input("  Discard 2 cards (e.g. '1 3'): ").strip()
            parts = raw.split()
            if len(parts) != 2:
                print("  Enter exactly 2 numbers separated by a space.")
                continue
            try:
                idx = [int(p) - 1 for p in parts]
            except ValueError:
                print("  Enter numbers only.")
                continue
            if not all(0 <= i < len(hand) for i in idx):
                print(f"  Numbers must be between 1 and {len(hand)}.")
                continue
            if idx[0] == idx[1]:
                print("  Choose 2 different cards.")
                continue

            discards = [hand[idx[0]], hand[idx[1]]]
            kept = [c for i, c in enumerate(hand) if i not in idx]
            print(f"  You discard: {discards[0]}  {discards[1]}")
            return kept, discards

    def _computer_discard(self, hand: list, has_crib: bool) -> tuple:
        """
        Computer picks 2 cards to discard.
        Strategy: maximise kept hand score; if we have the crib, also consider crib value.
        """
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
                # Penalise sending 5s or pairs to opponent's crib
                penalty = sum(2 for c in discard if c.rank == '5')
                penalty += sum(1 for c1, c2 in combinations(discard, 2) if c1.rank == c2.rank)
                crib_bonus = -penalty

            total = hand_score + crib_bonus
            if total > best_score:
                best_score = total
                best_keep = keep
                best_discard = discard

        return best_keep, best_discard

    # ── Pegging phase ────────────────────────────────────────

    def _computer_peg(self, playable: list, play_pile: list) -> Card:
        """
        Computer pegging: prefer plays that score points.
        Tiebreak: prefer lower-value cards (save high cards).
        """
        best_card = None
        best_pts = -1

        for card in playable:
            test_pile = play_pile + [card]
            pts, _ = score_pegging_play(test_pile)
            # Prefer scoring, then prefer lower value to save high cards
            score = pts * 100 - card.value
            if score > best_pts:
                best_pts = score
                best_card = card

        return best_card

    def _pegging_phase(self, player_hand: list, computer_hand: list):
        """Play out the pegging phase, alternating turns."""
        # Non-dealer leads
        turn = 'computer' if self.dealer == 'player' else 'player'
        print(f"\n  {'Computer' if self.dealer == 'player' else 'You'} lead the pegging.")

        while player_hand or computer_hand:
            # ── New sequence ──────────────────────────────
            play_pile = []
            count = 0
            last_played_by = None
            player_said_go = False
            computer_said_go = False

            while True:
                p_can = [c for c in player_hand if c.value + count <= 31]
                c_can = [c for c in computer_hand if c.value + count <= 31]

                # End-of-sequence: nobody can play
                if not p_can and not c_can:
                    if last_played_by and count != 31:
                        who = "You get" if last_played_by == 'player' else "Computer gets"
                        print(f"  Go! {who} 1 point for last card.")
                        if self._add_score(last_played_by, 1, "Last card"):
                            return
                    break

                # ── Player's turn ─────────────────────────
                if turn == 'player':
                    if not p_can:
                        if not player_said_go:
                            player_said_go = True
                            print(f"  You say 'Go'  (count: {count}, no card fits)")
                        turn = 'computer'
                        continue

                    # Show play state
                    pile_str = "  ".join(str(c) for c in play_pile) if play_pile else "(empty)"
                    print(f"\n  Play pile: {pile_str}   Count: {count}")
                    print(f"  Your playable cards: ", end="")
                    for i, c in enumerate(p_can):
                        print(f"[{i+1}]{c}", end="  ")
                    print()

                    while True:
                        raw = input("  Play a card: ").strip()
                        try:
                            choice = int(raw) - 1
                            if 0 <= choice < len(p_can):
                                break
                            print(f"  Enter 1–{len(p_can)}.")
                        except ValueError:
                            print("  Enter a number.")

                    card = p_can[choice]
                    player_hand.remove(card)
                    play_pile.append(card)
                    count += card.value
                    last_played_by = 'player'
                    print(f"  You play {card}   Count: {count}")

                    pts, bd = score_pegging_play(play_pile)
                    for line in bd:
                        print(f"    >>{line}")
                    if pts and self._add_score('player', pts, "Pegging"):
                        return

                    if count == 31:
                        print(f"  Thirty-one!")
                        break
                    turn = 'computer'

                # ── Computer's turn ───────────────────────
                else:
                    if not c_can:
                        if not computer_said_go:
                            computer_said_go = True
                            print(f"  Computer says 'Go'  (count: {count})")
                        turn = 'player'
                        continue

                    card = self._computer_peg(c_can, play_pile)
                    computer_hand.remove(card)
                    play_pile.append(card)
                    count += card.value
                    last_played_by = 'computer'

                    pile_str = "  ".join(str(c) for c in play_pile[:-1]) if len(play_pile) > 1 else "(empty)"
                    print(f"\n  Play pile: {pile_str}   Count: {count - card.value}")
                    print(f"  Computer plays {card}   Count: {count}")

                    pts, bd = score_pegging_play(play_pile)
                    for line in bd:
                        print(f"    >>{line}")
                    if pts and self._add_score('computer', pts, "Pegging"):
                        return

                    if count == 31:
                        print(f"  Thirty-one!")
                        break
                    turn = 'player'

            # After sequence: whoever didn't play last leads next
            if last_played_by == 'player':
                turn = 'computer'
            elif last_played_by == 'computer':
                turn = 'player'

    # ── Round ────────────────────────────────────────────────

    def _play_round(self, round_num: int):
        deck = Deck()

        print(f"\n{'-'*52}")
        print(f"  Round {round_num}  |  Dealer: {'YOU' if self.dealer == 'player' else 'COMPUTER'}")
        print(f"{'-'*52}")

        # Deal 6 cards each
        if self.dealer == 'player':
            player_hand = deck.deal(6)
            computer_hand = deck.deal(6)
        else:
            computer_hand = deck.deal(6)
            player_hand = deck.deal(6)

        crib = []

        # ── Discard phase ──────────────────────────────────
        print(f"\n+--- DISCARD -----------------------------------------------+")
        whose_crib = "your" if self.dealer == 'player' else "computer's"
        print(f"  Discard 2 cards to the {whose_crib} crib.")

        player_hand, player_discards = self._player_discard(player_hand)
        crib.extend(player_discards)

        computer_hand, computer_discards = self._computer_discard(computer_hand, self.dealer == 'computer')
        crib.extend(computer_discards)
        print(f"  Computer discards 2 cards.")

        # ── Cut ────────────────────────────────────────────
        print(f"\n+--- THE CUT -----------------------------------------------+")
        input("  Press Enter to cut the deck...")
        starter = deck.cut()
        print(f"  Starter card: {starter}")

        # Nibs: Jack as starter → 2 pts for dealer
        if starter.rank == 'J':
            print(f"  Nibs! The dealer gets 2 points.")
            if self._add_score(self.dealer, 2, "Nibs"):
                return

        # ── Pegging ────────────────────────────────────────
        print(f"\n+--- PEGGING -----------------------------------------------+")
        self._pegging_phase(list(player_hand), list(computer_hand))
        if self.game_over:
            return

        # ── Counting ───────────────────────────────────────
        print(f"\n+--- COUNTING ----------------------------------------------+")

        # Non-dealer counts first
        if self.dealer == 'player':
            # Computer is non-dealer → counts first
            print(f"\n  Computer's hand:")
            self._show_hand("  Cards", computer_hand, starter)
            c_score, c_bd = score_hand(computer_hand, starter)
            self._print_score_breakdown(c_bd, c_score)
            if self._add_score('computer', c_score, "Hand"):
                return

            print(f"\n  Your hand:")
            self._show_hand("  Cards", player_hand, starter)
            p_score, p_bd = score_hand(player_hand, starter)
            self._print_score_breakdown(p_bd, p_score)
            if self._add_score('player', p_score, "Hand"):
                return

            print(f"\n  Your crib:")
            self._show_hand("  Cards", crib, starter)
            crib_score, crib_bd = score_hand(crib, starter, is_crib=True)
            self._print_score_breakdown(crib_bd, crib_score)
            if self._add_score('player', crib_score, "Crib"):
                return

        else:
            # Player is non-dealer → counts first
            print(f"\n  Your hand:")
            self._show_hand("  Cards", player_hand, starter)
            p_score, p_bd = score_hand(player_hand, starter)
            self._print_score_breakdown(p_bd, p_score)
            if self._add_score('player', p_score, "Hand"):
                return

            print(f"\n  Computer's hand:")
            self._show_hand("  Cards", computer_hand, starter)
            c_score, c_bd = score_hand(computer_hand, starter)
            self._print_score_breakdown(c_bd, c_score)
            if self._add_score('computer', c_score, "Hand"):
                return

            print(f"\n  Computer's crib:")
            self._show_hand("  Cards", crib, starter)
            crib_score, crib_bd = score_hand(crib, starter, is_crib=True)
            self._print_score_breakdown(crib_bd, crib_score)
            if self._add_score('computer', crib_score, "Crib"):
                return

        # Switch dealer
        self.dealer = 'player' if self.dealer == 'computer' else 'computer'

    # ── Main loop ────────────────────────────────────────────

    def play(self):
        print()
        print("  +================================================+")
        print("  |           C R I B B A G E                     |")
        print("  |       Human  vs  Computer                     |")
        print("  |       First to 121 points wins!               |")
        print("  +================================================+")
        print()
        print("  Quick rules:")
        print("  - Deal 6 cards, discard 2 to the crib")
        print("  - Cut for a starter card (Jack starter = 2 pts 'Nibs')")
        print("  - Peg by playing cards alternately (target 31)")
        print("  - Count your hand (and crib if you're dealer)")
        print("  - Score: 15s=2, pairs=2, runs=1/card, flush=4-5")
        print()
        input("  Press Enter to start...")

        round_num = 1
        while not self.game_over:
            self.display_scores()
            self._play_round(round_num)
            round_num += 1

            if not self.game_over:
                self.display_scores()
                input("\n  Press Enter for the next round...")

        # Game over
        self.display_scores()
        print()
        if self.winner == 'player':
            print("  *** CONGRATULATIONS - YOU WIN! ***")
        else:
            print("  Computer wins. Better luck next time!")
        print()


# ─────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    try:
        game = CribbageGame()
        game.play()
    except KeyboardInterrupt:
        print("\n\n  Game quit. Goodbye!")
