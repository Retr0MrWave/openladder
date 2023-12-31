import trueskill
from matchmaking.models import Queue, Ticket, Rating, Match, Score
from datetime import *
import threading
import time
import schedule


MAX_WAIT_TIME = timedelta(minutes=1)
KEEP_ALIVE_TIME = timedelta(seconds=30)


class Player:
    def __init__(self, user: Ticket.user, rating: trueskill.Rating):
        self.user = user
        self.rating = rating


def split_format(format):
    num_players_per_match = 0
    team_sizes = []
    for p in format.split(','):
        num_players_per_match += int(p)
        team_sizes.append(int(p))
    return num_players_per_match, team_sizes


def get_ratings(tickets):
    players = []
    for ticket in tickets:
        mu = Rating.objects.get(user=ticket.user, game=ticket.queue.game).mu
        sigma = Rating.objects.get(user=ticket.user, game=ticket.queue.game).sigma
        players.append(Player(user=ticket.user, rating=trueskill.Rating(mu, sigma)))
    return players


def fair_sort(players):
    players.sort(key=lambda player: player.rating.mu)
    _len = len(players)
    new_players = []
    for i in range(_len//2):
        new_players.append(players[i])
        new_players.append(players[_len-i-1])
    return new_players


def split_into_teams(arr, team_sizes):
    teams = []
    current_index = 0
    for team_size in team_sizes:
        teams.append(arr[current_index:current_index+team_size])
        current_index += team_size
    return teams


def enough_time_passed(players, quality):
    for player in players:
        player_timestamp = Ticket.objects.get(user=player.user).timestamp
        now = datetime.now(timezone.utc)

        if (now-player_timestamp)/MAX_WAIT_TIME < 1-quality:
            return False
    return True


def create_scores(match, teams):
    for i in range(len(teams)):
        team_name = f'Team of {teams[i][0].user.first_name}'
        for player in teams[i]:
            score = Score(match=match, user=player.user, team=i, team_name=team_name)
            score.save()


def delete_tickets(teams):
    for team in teams:
        for player in team:
            Ticket.objects.get(user=player.user).delete()


def tick():
    new_matches = []

    for queue in Queue.objects.all():
        tickets = Ticket.objects.filter(queue=queue,
                                        upd_timestamp__gte=datetime.now(timezone.utc)-KEEP_ALIVE_TIME)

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
        for i in range(num_players-num_players_per_match+1):
            match = split_into_teams(ratings[i:i+num_players_per_match], team_sizes)

            quality = trueskill.quality(match)
            # print(quality)

            if quality <= max_quality:
                continue

            if not enough_time_passed(players[i:i+num_players_per_match], quality):
                continue

            max_quality = quality
            max_quality_match = split_into_teams(players[i:i+num_players_per_match], team_sizes)

        if max_quality == -1:
            continue

        match = Match(queue=queue, timestamp=datetime.now(timezone.utc))
        match.save()
        create_scores(match, max_quality_match)
        delete_tickets(max_quality_match)
        # print("MATCH FOUND!!!")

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


def match_has_concluded(match: Match) -> bool:
    scores = Score.objects.filter(match=match)
    for score in scores:
        if score.score is None:
            return False
    return True


def get_team_ratings_array(teams):
    ratings = []
    for team in teams:
        r = []
        for player in team:
            r.append(player.rating)
        ratings.append(r)
    return ratings


def get_ranks(teams, scores):
    res = []
    for team in teams:
        res.append(scores.get(user=team[0].user).score)
    ranks = [sorted(res).index(x) for x in res]
    return ranks


def update_ratings(match: Match):
    print('UPDATING RATINGS')
    scores = Score.objects.filter(match=match)
    teams = []
    for score in scores:
        while len(teams) <= score.team:
            teams.append([])

        rating = Rating.objects.get(user=score.user, game=score.match.queue.game)
        teams[score.team].append(Player(user=score.user,
                                        rating=trueskill.Rating(mu=rating.mu, sigma=rating.sigma)))

    ratings = get_team_ratings_array(teams)
    ranks = get_ranks(teams, scores)

    new_ratings = trueskill.rate(ratings, ranks)

    for i in range(len(new_ratings)):
        for j in range(len(new_ratings[i])):
            user = teams[i][j].user
            rating = Rating.objects.get(user=user, game=score.match.queue.game)
            score = Score.objects.get(user=user, match=match)

            score.rating_after = new_ratings[i][j].mu
            score.rating_delta = new_ratings[i][j].mu - rating.mu
            score.save()

            rating.mu = new_ratings[i][j].mu
            rating.sigma = new_ratings[i][j].sigma
            rating.save()
