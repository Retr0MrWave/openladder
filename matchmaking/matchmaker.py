import threading
import time
from datetime import UTC, datetime, timedelta

import schedule
import trueskill

from matchmaking.models import Match, Queue, Rating, Score, Ticket

MAX_WAIT_TIME = timedelta(minutes=1)
KEEP_ALIVE_TIME = timedelta(seconds=30)


class Player:
    def __init__(self, user: Ticket.user, rating: trueskill.Rating):
        self.user = user
        self.rating = rating


# Split the format string from db into an array of team sizes
def split_format(match_format):
    num_players_per_match = 0
    team_sizes = []
    for p in match_format.split(","):
        num_players_per_match += int(p)
        team_sizes.append(int(p))
    return num_players_per_match, team_sizes


# Get ratings for all players from the db and turn it into a TrueSkill object
def get_ratings(tickets):
    players = []
    for ticket in tickets:
        mu = Rating.objects.get(user=ticket.user, game=ticket.queue.game).mu
        sigma = Rating.objects.get(user=ticket.user, game=ticket.queue.game).sigma
        players.append(Player(user=ticket.user, rating=trueskill.Rating(mu, sigma)))
    return players


# Sort players in a "fair" order, meaning first comes the lowest rated player, then the highest, then the second lowest,
# then the second highest, etc.
def fair_sort(players):
    players.sort(key=lambda player: player.rating.mu)
    _len = len(players)
    new_players = []
    for i in range(_len // 2):
        new_players.append(players[i])
        new_players.append(players[_len - i - 1])
    if _len % 2 != 0:
        new_players.append(players[_len // 2])
    return new_players


# Split players into arrays representing teams
def split_into_teams(arr, team_sizes):
    teams = []
    current_index = 0
    for team_size in team_sizes:
        teams.append(arr[current_index : current_index + team_size])
        current_index += team_size
    return teams


# Check if enough the player has spent enough time in the queue to settle for a match of this quality
# This is done so that a player that has just joined a queue can wait a bit in case a better quality match is found
# instead of immediately putting them into a bad one
def enough_time_passed(players, quality):
    for player in players:
        player_timestamp = Ticket.objects.get(user=player.user).timestamp
        now = datetime.now(UTC)

        if (now - player_timestamp) / MAX_WAIT_TIME < 1 - quality:
            return False
    return True


# Create Score objects for this match in the db
def create_scores(match, teams):
    for i in range(len(teams)):
        captain_name = (
            teams[i][0].user.username
            if len(teams[i][0].user.first_name.strip()) == 0
            else teams[i][0].user.first_name
        )
        print(
            "DEBUG: firstname:",
            teams[i][0].user.first_name,
            "username:",
            teams[i][0].user.username,
            "captain:",
            captain_name,
        )
        team_name = f"Team of {captain_name}"
        for player in teams[i]:
            score = Score(match=match, user=player.user, team=i, team_name=team_name)
            score.save()


# Remove players who found a match from the queue
def delete_tickets(teams):
    for team in teams:
        for player in team:
            Ticket.objects.get(user=player.user).delete()


# This function runs every 2 seconds and tries to find the highest quality match in each queue
# Then for this match it checks if all players are ok to settle for a match of this quality (see enough_time_passed)
# And if they are - removes them from the queue and puts them in a match
def tick():
    new_matches = []

    for queue in Queue.objects.all():
        tickets = Ticket.objects.filter(
            queue=queue, upd_timestamp__gte=datetime.now(UTC) - KEEP_ALIVE_TIME
        )

        num_players = len(tickets)
        num_players_per_match, team_sizes = split_format(queue.match_format)
        # print(queue.queue_name, num_players, num_players_per_match)

        if num_players < num_players_per_match:
            continue

        players = fair_sort(get_ratings(tickets))

        # Array of ratings only needed for trueskill
        ratings = [player.rating for player in players]

        max_quality = -1
        max_quality_match = []
        for i in range(num_players - num_players_per_match + 1):
            match = split_into_teams(ratings[i : i + num_players_per_match], team_sizes)

            quality = trueskill.quality(match)
            # print(quality)

            if quality <= max_quality:
                continue

            if not enough_time_passed(players[i : i + num_players_per_match], quality):
                continue

            max_quality = quality
            max_quality_match = split_into_teams(players[i : i + num_players_per_match], team_sizes)

        if max_quality == -1:
            continue

        match = Match(queue=queue, timestamp=datetime.now(UTC))
        match.save()
        create_scores(match, max_quality_match)
        delete_tickets(max_quality_match)

        new_matches.append(match)

    return new_matches


def run_continuously(interval=1):
    """Continuously run, while executing pending jobs at each
    elapsed time interval.
    @return cease_continuous_run: threading. Event which can
    be set to cease continuous run. Please note that it is
    *intended behavior that run_continuously() does not run
    missed jobs*. For example, if you've registered a job that
    should run every minute and you set a continuous run
    interval of one hour then your job won't be run 60 times
    at each interval but only once.
    """
    cease_continuous_run = threading.Event()

    class ScheduleThread(threading.Thread):
        @classmethod
        def run(cls):
            while not cease_continuous_run.is_set():
                schedule.run_pending()
                time.sleep(interval)

    continuous_thread = ScheduleThread()
    continuous_thread.start()
    return cease_continuous_run


# Get ratings of everyone in the team as an array
def get_team_ratings_array(teams):
    ratings = []
    for team_num in teams:
        r = []
        for player in teams[team_num]:
            r.append(player.rating)
        ratings.append(r)
    return ratings


# Get ranks of each team in a match (for games with 2 teams this is just 0 for the winner and 1 for the loser
# in multi team games it's what place the team got with the winner being 0th place, runner-up 1st and so on)
def get_ranks(teams, scores):
    res = []
    for team_num in teams:
        res.append(scores.get(user=teams[team_num][0].user).score)
    ranks = [sorted(res).index(x) for x in res]
    return ranks[::-1]


# After a match has concluded, this function gathers participants ratings and updates them based on the matches result
def update_ratings(match: Match):
    scores = Score.objects.filter(match=match).order_by("team", "score_id")
    teams = {}
    for score in scores:
        if score.team not in teams:
            teams[score.team] = []

        rating = Rating.objects.get(user=score.user, game=score.match.queue.game)
        teams[score.team].append(
            Player(user=score.user, rating=trueskill.Rating(mu=rating.mu, sigma=rating.sigma))
        )

    ratings = get_team_ratings_array(teams)
    ranks = get_ranks(teams, scores)

    print(ratings, ranks)
    new_ratings = trueskill.rate(ratings, ranks)

    for i, new_ratings_team in enumerate(new_ratings):
        for j, new_rating in enumerate(new_ratings_team):
            user = teams[i][j].user
            rating = Rating.objects.get(user=user, game=match.queue.game)
            score = Score.objects.get(user=user, match=match)

            score.rating_after = new_rating.mu
            score.rating_delta = new_rating.mu - rating.mu
            score.sigma_before = rating.sigma
            score.sigma_after = new_rating.sigma
            score.save()

            rating.mu = new_rating.mu
            rating.sigma = new_rating.sigma
            rating.save()
