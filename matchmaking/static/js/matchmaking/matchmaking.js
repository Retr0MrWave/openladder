let currentQueueingTime = 0
let update_elapsed_time_intervalID = 0
let poll_queue_data_intervalID = 0
let queue_created = false
let _data_lookup

function get_csrf_token() {
    return $("meta[name='csrf-token']").attr("content")
}

function start_queueing_and_redirect(queue_id) {
    let $queue_btn = $(`#queue-start-container-${queue_id}`)
    $queue_btn.find('button').css('display', 'none')
    $queue_btn.find('div.spinner-border').css('display', 'inline-block')

    start_queueing(queue_id)

    window.location.href = '/matchmaking/'
}

function start_queueing(queue_id) {
    let postData = {
        csrfmiddlewaretoken: get_csrf_token(),
        queue_id: queue_id
    }

    $.post('/api/mm/start_queueing/', postData).fail(function (data) {
            console.warn(data)
            alert(`error on starting to queue, see console for detail ${data.statusCode}: ${data.statusText}`)
        })

}

let cancelled_queueing = false;
// this should only be true when queueing was cancelled but there passed not more than 4 seconds from that. Used
// to prevent updating data of website with content that was sent by server earlier but was parsed after cancelling.

function stop_queueing() {
    $.post('/api/mm/stop_queueing/', { csrfmiddlewaretoken: get_csrf_token() })
    clearInterval(update_elapsed_time_intervalID)
    update_elapsed_time_intervalID = 0

    update_queueing_card('cancel')
    cancelled_queueing = true;

    $('#mm-status-queue-card-timer').text('')

    setTimeout(function () {
        if (!cancelled_queueing) return

        clearInterval(update_elapsed_time_intervalID)
        update_elapsed_time_intervalID = 0

        cancelled_queueing = false;
    }, 4000)
}

function go_to_match() {
    window.location.href = '/matchmaking/found_match/'
}

function get_static_url(path) {
    return `${static_url}${path}`
}

function create_mm_queue_card() {
    $('#mm-status-queue-card-container').html(matchmakingQueueCardTemplate())
}

function find_matches() {
    window.location.href = '/matchmaking/games/'
}

function get_data_lookup() {
    if (_data_lookup === undefined) {
        _data_lookup = {
            'searching': {
                'text': 'Searching for a match - ',
                'btn': () => abortQueueingBtn(),
                'img': get_static_url('img/Utility/multicolor/search.png'),
                'btn_click': () => stop_queueing(),
                'hide_timer': false
            },
            'match_found': {
                'text': 'Match found! - ',
                'btn': () => goToMatchBtn(),
                'img': get_static_url('img/Utility/multicolor/done.png'),
                'btn_click': () => go_to_match(),
                'hide_timer': true
            },
            'cancel': {
                'text': 'Canceled search',
                'btn': () => ``,
                'img': get_static_url('img/Utility/multicolor/cancel.png'),
                'btn_click': () => {},
                'hide_timer': true
            },
            'not_searching': {
                'text': 'Find new matches',
                'btn': () => findMatchBtn(),
                'img': get_static_url('img/Utility/multicolor/create.png'),
                'btn_click': () => find_matches(),
                'hide_timer': true
            }
        }
    }

    return _data_lookup
}

function update_queueing_card(status) {
    console.warn(status)

    if (cancelled_queueing) return

    let $queue_status_text = $('#mm-status-queue-card-text')
    if ($queue_status_text.length === 0) {
        if (status !== 'cancel') create_mm_queue_card()
    }
    if ($queue_status_text.data('status') !== status) {
        $queue_status_text.data('status', status)

        $queue_status_text.text(get_data_lookup()[status]['text'])
        $('#mm-status-queue-card-btn').html(get_data_lookup()[status]['btn']())
        $('#mm-status-queue-card-img').attr('src', get_data_lookup()[status]['img'])

        if (get_data_lookup()[status]['hide_timer']) $('#mm-status-queue-card-timer').text('')

        $('#mm-status-queue-card-btn').unbind('click')
        $('#mm-status-queue-card-btn').find('button').click(function () {
            get_data_lookup()[status]['btn_click']()
        })
    }

}

function verbose_elapsed_time(milliseconds) {
    /** - date initialized from milliseconds converts to string;
    - ISOString is e.g. 1970-01-01T00:07:10.000Z;
    - then we take only the time part (00:07:10) **/
    let time = new Date(milliseconds).toISOString().substring(11, 19)
    let hour = time.substring(0, 2)
    if (hour === '00') return time.substring(3)
    else return time
}

function update_mm_timer() {
    // TODO: matchmaking progress should be updated through api calls to the server or through
    // 'keep_alive' post responses, so that timer can be dynamically hidden or shown depending on
    // status right now, not just initialize and since then it will work forever.
    let $timer = $('#nav-mm-timer')

    if ($timer.length === 0) return

    currentQueueingTime += 1000
    let elapsed_time = verbose_elapsed_time(currentQueueingTime)
    $timer.text(elapsed_time)

    if ($('#mm-status-queue-card').length !== 0) {
        $('#mm-status-queue-card-timer').text(elapsed_time)
    }
}

function hide_mm_timer() {
    clearInterval(update_elapsed_time_intervalID)
    update_elapsed_time_intervalID = 0

    $('#nav-mm-general-container').html('')
}

function poll_and_update_queue_data() {
    $.post('/api/mm/get_queue_data/', { csrfmiddlewaretoken: get_csrf_token() }, function (data) {
        if ($('#mm-status-queue-card-container').length !== 0) update_queueing_card(data['status'])
        if (data['is_queueing'] && !queue_created) {
            check_then_initialize_mm_timer(data['is_queueing'], data['queue_full_name'], data['queueing_time'])
        }
        if (!data['is_queueing'] && queue_created) {
            hide_mm_timer()
        }
    })
}

function initialize_mm_timer(queue_name, init_seconds) {
    currentQueueingTime = init_seconds * 1000

    update_mm_timer()
    update_elapsed_time_intervalID = setInterval(update_mm_timer, 1000)
}

function check_then_initialize_mm_timer(is_queueing, queue_name, queue_time) {
    if (!is_queueing) {
        queue_created = false
        hide_mm_timer()
    } else {
        queue_created = true

        // too big difference with the server
        if (Math.abs(queue_time * 1000 - currentQueueingTime) > 3000) {
            console.log('big diff with server, reset timer')
            currentQueueingTime = queue_time * 1000
        }

        if (update_elapsed_time_intervalID === 0) {
            initialize_mm_timer(queue_name, queue_time)
            $('#nav-mm-general-container').html(navMMBadge(queue_name, verbose_elapsed_time(queue_time * 1000)))
        }
    }
}

function fill_player_table() {
    let user_id = $('.player-cell').attr('id')
}

function poll_and_update_rating_data() {
    $('.game-rating-container').each(function () {
        let game_id = $(this).data('game')
        let rating_span = $(this).children('span').first()
        $.post('/api/mm/get_rating_data/', { game_id: game_id, csrfmiddlewaretoken: get_csrf_token() }, function (data) {
            rating_span.text(data['rating'])
            rating_span.removeClass('placeholder-glow disabled placeholder')
        })
    })
}

function poll_and_update_match_history() {
    $.post('/api/mm/get_match_history/', { num_per_page: 10, csrfmiddlewaretoken: get_csrf_token() }, function (data) {
        console.log(data)

        $('.match-history').children().not('.template-card').remove()

        let $template_card = $('.template-card')

        data.forEach(function (match) {
            let $card = $template_card.clone().appendTo('.match-history')

            $card.removeClass('template-card placeholder')

            $card.children('a').attr('href', '/matchmaking/match/' + match['match_id'].toString())

            let $card_body = $card.children('a').children('.card-body').first()

            $card_body.children('.float-start').children().first().text(match['queue'] + ' at ' + match['timestamp'])

            let $rating_span = $card_body.children('.float-end').children('.match-rating-container').children().first()

            if (match['rating_delta'] >= 0) {
                $rating_span.html(match['rating_after'].toString() + ' (<span class=\"rating-gain">+' + match['rating_delta'].toString() + '</span>)')
            } else {
                $rating_span.html(match['rating_after'].toString() + ' (<span class=\"rating-loss">' + match['rating_delta'].toString() + '</span>)')
            }

            $rating_span.removeClass('placeholder-glow disabled placeholder')
            $rating_span.removeAttr('style')

            $card.css('display', 'inherit')
        })

        $template_card.css('display', 'none')
    })
}
