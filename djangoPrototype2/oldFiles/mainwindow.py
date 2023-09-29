import tkinter as tk
import requests
from hashlib import sha256

action = 'exit'

def login():
    global action
    action = 'login'
    global win
    win.destroy()

def register():
    global action
    action = 'register'
    global win
    win.destroy()

def run():
    global win
    win = tk.Tk()

    win.title("Project")
    win.geometry('800x600')

    btn_login = tk.Button(win, text="Log in", command=login)
    btn_register = tk.Button(win, text="Register", command=register)

    btn_login.grid()
    btn_register.grid()

    win.mainloop()

    global action
    return action
