from django.contrib.auth.decorators import login_required
from django.shortcuts import render


@login_required
def homepage(request):
    user_first_name = request.user.first_name
    return render(request, 'homepage.html', locals())
