let chart

function poll_and_update_stat_cards () {
    $.post('/api/stats/get_user_stats/', {csrfmiddlewaretoken: get_csrf_token()}, function (data) {
        console.log(data)

        $('.mm-stat-card-mpg').children().first().text(data['most_played_game'])

        $('.mm-stat-card-rank').children().first().text('#' + data['rank'])
        if (data['rank'] == 1) {
            $('.mm-stat-card-rank').children().first().css('color', '#ffe369')
        } else if (data['rank'] == 2) {
            $('.mm-stat-card-rank').children().first().css('color', '#dbfff5')
        } else if (data['rank'] == 3) {
            $('.mm-stat-card-rank').children().first().css('color', '#703027')
        }

        $('.mm-stat-card-matches').children().first().text(data['num_matches'])
    })
}

function create_graph () {
    chart = new Chart($('canvas'), {
        type: 'line',
        data: {
            datasets: [{
                label: 'Rating',
                data:  []
            }],
        },
        options: {
            locale: 'fr' // Makes 4-digit numbers look like 2 500 instead of 2,500
        }
    })
}

function poll_and_update_rating_graph () {
    $.post('/api/stats/get_game_stats/', {
        game_id: $('canvas').data('game_id'),
        csrfmiddlewaretoken: get_csrf_token()
    }, function (data) {
        console.log(data)

        chart.data.datasets[0].data = data
        chart.update()
    })
}
