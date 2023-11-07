function start_queueing(queue_id, csrf_token) {
    $.post('/api/mm/start_queueing/', { csrfmiddlewaretoken: csrf_token, queue_id: queue_id })
    window.location.href = '/matchmaking/queue_status/'
}

function stop_queueing(csrf_token) {
    $.post('/api/mm/stop_queueing/', { csrfmiddlewaretoken: csrf_token })
    window.location.href = '/matchmaking/queue_status/'
}