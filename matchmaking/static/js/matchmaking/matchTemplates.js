// Team names are plain text: set the input's value, never write the name into HTML
const teamTableTitleInput = (title) => $('<div class="input-group" style="width: 150px">').append(
    $('<input type="text" class="form-control" placeholder="Team name" aria-label="Team name">').val(title)
)
