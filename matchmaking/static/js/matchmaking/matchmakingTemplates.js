const abortQueueingBtn = () => `
<button type="button" class="btn btn-danger"">
    Stop queueing
</button>
`

const goToMatchBtn = () => `
<button type="button" class="btn btn-primary">
    Go to match
</button>
`

const matchmakingQueueCardTemplate = () => `
<div class="card mb-3" style="user-select: none" id="mm-status-queue-card">
    <div class="card-body clearfix queue-card">
        <div class="float-start fs-3 fw-semibold">
            <img id="mm-status-queue-card-img" src=""
                 width="34px" style="vertical-align: text-bottom; margin-right: 7px" alt="searching match">
            <span id="mm-status-queue-card-text">Searching for a match</span>
            <span id="mm-status-queue-card-timer"></span>
        </div>
        <div class="float-end" id="mm-status-queue-card-btn">
        </div>
    </div>
</div>
`

const findMatchBtn = () => `
<button type="button" class="btn btn-success">
    Start queueing
</button>
`

const navMMBadge = (queue_name, queue_time) => `
<a href="/matchmaking/" style="text-decoration: none">
    <div class="badge text-bg-success" id="nav-mm-status-container" style="user-select: none; cursor: pointer">
        Searching for ${queue_name} - <span id="nav-mm-timer">${queue_time}</span>
    </div>
</a>
`

const matchHistoryTemplate = (match_id, match_title) => `
<div class="card mb-3" style="user-select: none" id="match-history-${match_id}">
    <a href="/matchmaking/match/${match_id}">
        <div class="card-body clearfix match-card">
            <div class="float-start fs-3 fw-semibold">
                <span class="match-card-title">${match_title}</span>
            </div>
            <div class="float-end">
                <div class="float-start mt-1 me-3 match-rating-container">
                    <span class="" style="width: 64px" class="match-rating-data"></span>
                </div>
                <div class="float-end match-choose-container">
                    <img class="match-arrow-right"
                         src="${get_static_url('img/Utility/white/arrow_right_white.svg')}" width="20px"
                         alt="go to game queues"
                         style="vertical-align: -webkit-baseline-middle;">
                </div>
            </div>
        </div>
    </a>
</div>
`

const ratingGainCardTemplate = (rating_after, rating_delta) => `
${rating_after} 
<span class="rating-gain">${rating_delta}</span>
`

const ratingLossCardTemplate = (rating_after, rating_delta) => `
${rating_after}
<span class="rating-delta">${rating_delta}</span>
`
