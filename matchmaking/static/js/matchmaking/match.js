let poll_match_data

function show_edit_apply_btns(team_id) {
    $(`#team-table-${team_id}-edit-btn-container`).css('display', 'none')
    $(`#team-table-${team_id}-edit-apply-container`).css('display', 'inline-block')
}

function hide_edit_apply_btns(team_id) {
    $(`#team-table-${team_id}-edit-btn-container`).css('display', 'inline-block')
    $(`#team-table-${team_id}-edit-apply-container`).css('display', 'none')
}

function bind_apply_btn_listener(match_id, team_id) {
    let id = `#team-table-${team_id}-edit-apply-btn`

    $(id).unbind('click')
    $(id).click(function () {
        rename_match_team_apply(match_id, team_id)
    })
}

function bind_cancel_btn_listener(match_id, team_id) {
    let id = `#team-table-${team_id}-edit-cancel-btn`

    $(id).unbind('click')
    $(id).click(function () {
        rename_match_team_cancel(match_id, team_id)
    })
}

function rename_match_team(match_id, team_id) {
    console.log(match_id, team_id)
    show_edit_apply_btns(team_id)

    bind_apply_btn_listener(match_id, team_id)
    bind_cancel_btn_listener(match_id, team_id)

    $(`#team-table-${team_id}-title`).html(teamTableTitleInput(poll_match_data[team_id]['name']))
}

function submit_scores(match_id) {
    $('.team-score-input-container').each(function () {
        let score_value = parseInt($(this).find('.team-score-input').val())
        let team_num = parseInt($(this).data('team'))

        $.post('/api/mm/set_match_score/', {
            match_id: match_id, team_num: team_num, score: score_value, csrfmiddlewaretoken: get_csrf_token()
        }, function (data) {
            window.location.href = '/matchmaking/'
        }).fail(function (data) {
            console.warn(data)
        })
    })
}

function set_team_name(match_id, new_team_name) {
    $.post('/api/mm/set_match_team_name/', {
        match_id: match_id, team_name: new_team_name, csrfmiddlewaretoken: get_csrf_token()
    }).fail(function (data) {
        console.warn(data)
    })
}

function rename_match_team_apply(match_id, team_id) {
    hide_edit_apply_btns(team_id)
    let new_team_name = $(`#team-table-${team_id}-title`).find('input').val()
    let old_team_name = poll_match_data[team_id]['name']
    console.warn(new_team_name)
    if (typeof new_team_name !== 'undefined' && old_team_name !== new_team_name) {
        set_team_name(match_id, new_team_name)
        $(`#team-table-${team_id}-title`).html(new_team_name)
    } else {
        // don't set new team name
        $(`#team-table-${team_id}-title`).html(old_team_name)
    }
}

function rename_match_team_cancel(match_id, team_id) {
    hide_edit_apply_btns(team_id)
    $(`#team-table-${team_id}-title`).html(poll_match_data[team_id]['name'])
}

function poll_match_status(match_id) {
    $.post('/api/mm/get_match_data/', {match_id: match_id, csrfmiddlewaretoken: get_csrf_token()}, function (data) {
        poll_match_data = data
        console.log(data)
    })
}
