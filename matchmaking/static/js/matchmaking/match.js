let poll_teams_data
let teams_being_edited = {}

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
        teams_being_edited[team_id] = false
    })
}

function bind_cancel_btn_listener(match_id, team_id) {
    let id = `#team-table-${team_id}-edit-cancel-btn`

    $(id).unbind('click')
    $(id).click(function () {
        rename_match_team_cancel(match_id, team_id)
        teams_being_edited[team_id] = false
    })
}

function rename_match_team(match_id, team_id) {
    console.log(match_id, team_id)
    teams_being_edited[team_id] = true
    show_edit_apply_btns(team_id)

    bind_apply_btn_listener(match_id, team_id)
    bind_cancel_btn_listener(match_id, team_id)

    $(`#team-table-${team_id}-title`).empty().append(teamTableTitleInput(poll_teams_data[team_id]['name']))
}

function submit_scores() {
    let match_id = parseInt($('.score-submit-btn').data('match_id'))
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
    let old_team_name = poll_teams_data[team_id]['name']
    console.warn(new_team_name)
    if (typeof new_team_name !== 'undefined' && old_team_name !== new_team_name) {
        set_team_name(match_id, new_team_name)
        $(`#team-table-${team_id}-title`).text(new_team_name)
    } else {
        // don't set new team name
        $(`#team-table-${team_id}-title`).text(old_team_name)
    }
}

function rename_match_team_cancel(match_id, team_id) {
    hide_edit_apply_btns(team_id)
    $(`#team-table-${team_id}-title`).text(poll_teams_data[team_id]['name'])
}

function confirm_score(correct) {
    let match_id = $('.btn-success').data('match_id')
    $.post('/api/mm/set_score_confirmed/', {
        match_id: match_id, correct: correct, csrfmiddlewaretoken: get_csrf_token()
    }, function (data) {
        window.location.href = '/matchmaking/'
    }).fail(function (data) {
        console.warn(data)
    })
}

function score_confirmation_mode() {
    let $submit_btn = $('.score-submit-btn')
    let $confirm_btn = $submit_btn.clone()
    let $deny_btn = $submit_btn.clone()

    $confirm_btn.removeClass('score-submit-btn')
    $deny_btn.removeClass('score-submit-btn')

    $confirm_btn.on('click', function () { confirm_score(true) })
    $deny_btn.on('click', function () { confirm_score(false) })

    $confirm_btn.addClass('btn-success')
    $deny_btn.addClass('btn-danger')

    $confirm_btn.text('Confirm scores')
    $deny_btn.text('Deny scores')

    $confirm_btn.appendTo($submit_btn.parent())
    $deny_btn.appendTo($submit_btn.parent())
    $submit_btn.remove()
}

function poll_match_status(match_id) {
    $.post('/api/mm/get_match_data/', {match_id: match_id, csrfmiddlewaretoken: get_csrf_token()}, function (data) {
        poll_teams_data = data['teams']
        console.log(data)

        for (const team of data['teams']) {
            if (!(team.num in teams_being_edited) || !teams_being_edited[team.num]) {
                console.log('rename team #', team.num, 'to', team.name)
                $(`#team-table-${team.num}-title`).text(team.name)
            }
        }

        if (data['has_concluded']) {
            $('.team-score-input').each(function () {
                let team_num = $(this).parent().data('team')
                $(this).prop('disabled', true).val(data['teams'][team_num]['score'])
            })
            $('.btns-container').remove()
        } else if (data['needs_confirmation']) {
            $('.team-score-input').each(function () {
                let team_num = $(this).parent().data('team')
                $(this).prop('disabled', true).val(data['teams'][team_num]['score'])
            })
            score_confirmation_mode()
        }
    })
}
