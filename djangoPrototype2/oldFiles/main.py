import mainwindow
import login
import register

action = mainwindow.run()
print(action)
if action == 'login':
    login.run()
elif action == 'register':
    register.run()

print("Bye!")
