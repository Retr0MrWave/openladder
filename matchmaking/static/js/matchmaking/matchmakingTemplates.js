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