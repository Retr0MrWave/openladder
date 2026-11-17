from django.test import SimpleTestCase, TestCase

from matchmaking.api.testing import make_match, make_queue, make_user
from matchmaking.matchmaker import rate, update_ratings
from matchmaking.models import Rating, Score
from matchmaking.ratings import (
    DEFAULT_MU,
    DEFAULT_SIGMA,
    PROVISIONAL_SIGMA,
    display_delta,
    display_rating,
    display_rating_after,
    is_provisional,
    ordinal,
    ordinal_expression,
    provisional_q,
)


class DisplayTests(SimpleTestCase):
    def test_new_player(self):
        self.assertEqual(display_rating(DEFAULT_MU, DEFAULT_SIGMA), 1500)
        self.assertEqual(display_rating(25.0, 8.333), 1500)  # what the old pages created
        self.assertAlmostEqual(ordinal(DEFAULT_MU, DEFAULT_SIGMA), 0)

    def test_display_rating(self):
        # 1500 + 24 * (mu - 3 * sigma)
        self.assertEqual(display_rating(30.0, 5.0), 1860)
        self.assertEqual(display_rating(20.0, 2.0), 1836)
        self.assertEqual(display_rating(10.0, 8.0), 1164)

    def test_display_rating_rounds_to_an_int(self):
        rating = display_rating(25.01, 25 / 3)  # 1500.24
        self.assertIsInstance(rating, int)
        self.assertEqual(rating, 1500)
        self.assertEqual(display_rating(25.03, 25 / 3), 1501)  # 1500.72
        self.assertEqual(display_rating(24.98, 25 / 3), 1500)  # 1499.52

    def test_uncertainty_lowers_the_rating(self):
        self.assertLess(display_rating(30.0, 6.0), display_rating(30.0, 5.0))

    def test_display_rating_after(self):
        self.assertEqual(display_rating_after(rating_after=30.0, sigma_after=5.0), 1860)
        self.assertIsNone(display_rating_after(rating_after=None, sigma_after=None))
        # Rated before sigmas were stored
        self.assertIsNone(display_rating_after(rating_after=30.0, sigma_after=None))

    def test_display_delta(self):
        # From (25, 25/3), shown as 1500, to (28, 7), shown as 1668
        self.assertEqual(
            display_delta(
                rating_after=28.0, rating_delta=3.0, sigma_before=DEFAULT_SIGMA, sigma_after=7.0
            ),
            168,
        )
        # A loss: from (25, 25/3) to (22, 7), shown as 1500 and 1524. The
        # displayed rating still rises, because the estimate got more certain.
        self.assertEqual(
            display_delta(
                rating_after=22.0, rating_delta=-3.0, sigma_before=DEFAULT_SIGMA, sigma_after=7.0
            ),
            24,
        )
        # From (30, 5) to (28, 5): 1860 to 1812
        self.assertEqual(
            display_delta(rating_after=28.0, rating_delta=-2.0, sigma_before=5.0, sigma_after=5.0),
            -48,
        )

    def test_display_delta_adds_up(self):
        # The delta is the difference of the displayed ratings, not the rounded
        # difference of the exact ones (1.2 here)
        before = (15.0175, 5.0)  # 1500.42, shown as 1500
        after = (15.0675, 5.0)  # 1501.62, shown as 1502
        delta = display_delta(
            rating_after=after[0],
            rating_delta=after[0] - before[0],
            sigma_before=before[1],
            sigma_after=after[1],
        )
        self.assertEqual(delta, 2)
        self.assertEqual(display_rating(*before) + delta, display_rating(*after))

    def test_display_delta_without_values(self):
        values = {
            "rating_after": 28.0,
            "rating_delta": 3.0,
            "sigma_before": 8.0,
            "sigma_after": 7.0,
        }
        for missing in values:
            with self.subTest(missing=missing):
                self.assertIsNone(display_delta(**(values | {missing: None})))

    def test_is_provisional(self):
        self.assertTrue(is_provisional(DEFAULT_SIGMA))
        self.assertTrue(is_provisional(PROVISIONAL_SIGMA + 0.01))
        self.assertFalse(is_provisional(PROVISIONAL_SIGMA))
        self.assertFalse(is_provisional(1.0))


class ProvisionalCalibrationTests(SimpleTestCase):
    """How many matches a player stays provisional for, as docs/ratings.md says."""

    def matches_until_established(self, team_sizes, opponent_sigma=None):
        """
        Matches until a new player is established, when every match is even:
        everyone has the player's skill, and the same sigma or `opponent_sigma`.
        The player's team finishes in each place in turn.
        """
        sigma = DEFAULT_SIGMA
        for played in range(1, 100):
            others = sigma if opponent_sigma is None else opponent_sigma
            teams = [
                [
                    (DEFAULT_MU, sigma if index == 0 and seat == 0 else others)
                    for seat in range(size)
                ]
                for index, size in enumerate(team_sizes)
            ]
            scores = [(played + index) % len(teams) for index in range(len(teams))]
            new_teams, _ = rate(teams, scores)
            sigma = new_teams[0][0][1]
            if not is_provisional(sigma):
                return played
        raise AssertionError("Still provisional after 100 matches")

    def test_new_player_is_provisional(self):
        self.assertEqual(PROVISIONAL_SIGMA, 6.25)
        self.assertTrue(is_provisional(DEFAULT_SIGMA))

    def test_one_against_one(self):
        self.assertEqual(self.matches_until_established([1, 1]), 10)
        self.assertEqual(self.matches_until_established([1, 1], opponent_sigma=3.0), 6)

    def test_other_formats(self):
        self.assertEqual(self.matches_until_established([1, 1, 1]), 12)
        self.assertEqual(self.matches_until_established([2, 2]), 17)


class DatabaseExpressionTests(TestCase):
    def make_ratings(self, values):
        game = make_queue().game
        return [
            Rating.objects.create(user=make_user(f"player{i}"), game=game, mu=mu, sigma=sigma)
            for i, (mu, sigma) in enumerate(values)
        ]

    def test_ordinal_expression(self):
        self.make_ratings(
            [
                (DEFAULT_MU, DEFAULT_SIGMA),  # ordinal 0
                (35.0, 7.0),  # ordinal 14
                (30.0, 4.0),  # ordinal 18
                (28.0, 4.5),  # ordinal 14.5
                (24.0, 2.0),  # ordinal 18
                (20.0, 4.0),  # ordinal 8
            ]
        )
        ratings = Rating.objects.annotate(ordinal=ordinal_expression()).order_by(
            ordinal_expression().desc(), "rating_id"
        )
        for rating in ratings:
            self.assertAlmostEqual(rating.ordinal, ordinal(rating.mu, rating.sigma))
        self.assertEqual(
            [(rating.mu, rating.sigma) for rating in ratings],
            [(30.0, 4.0), (24.0, 2.0), (28.0, 4.5), (35.0, 7.0), (20.0, 4.0), (25.0, 25 / 3)],
        )

    def test_provisional_q(self):
        ratings = self.make_ratings(
            (DEFAULT_MU, sigma)
            for sigma in [
                DEFAULT_SIGMA,
                PROVISIONAL_SIGMA + 0.01,
                PROVISIONAL_SIGMA,
                PROVISIONAL_SIGMA - 0.01,
                1.0,
            ]
        )
        provisional = {rating for rating in ratings if is_provisional(rating.sigma)}
        self.assertEqual(len(provisional), 2)
        self.assertEqual(set(Rating.objects.filter(provisional_q())), provisional)
        self.assertEqual(set(Rating.objects.exclude(provisional_q())), set(ratings) - provisional)


class UpdateRatingsTests(TestCase):
    def test_stores_the_rating_changes(self):
        alice, bob = make_user("alice"), make_user("bob")
        queue = make_queue()
        match = make_match(queue, [[alice], [bob]], scores=[11, 7], confirmed={alice, bob})
        Rating.objects.filter(user=bob).update(mu=27.0, sigma=6.0)

        update_ratings(match)

        for user, mu_before, sigma_before in [
            (alice, DEFAULT_MU, DEFAULT_SIGMA),
            (bob, 27.0, 6.0),
        ]:
            with self.subTest(user=user.username):
                score = Score.objects.get(match=match, user=user)
                rating = Rating.objects.get(user=user, game=queue.game)
                self.assertEqual(score.rating_after, rating.mu)
                self.assertAlmostEqual(score.rating_delta, rating.mu - mu_before)
                self.assertEqual(score.sigma_before, sigma_before)
                self.assertEqual(score.sigma_after, rating.sigma)
                self.assertLess(rating.sigma, sigma_before)

        alice_score = Score.objects.get(match=match, user=alice)
        bob_score = Score.objects.get(match=match, user=bob)
        self.assertGreater(alice_score.rating_delta, 0)
        self.assertLess(bob_score.rating_delta, 0)
        self.assertEqual(
            display_rating_after(
                rating_after=alice_score.rating_after, sigma_after=alice_score.sigma_after
            ),
            display_rating(DEFAULT_MU, DEFAULT_SIGMA)
            + display_delta(
                rating_after=alice_score.rating_after,
                rating_delta=alice_score.rating_delta,
                sigma_before=alice_score.sigma_before,
                sigma_after=alice_score.sigma_after,
            ),
        )
