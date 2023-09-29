import tkinter as tk
from tkinter import messagebox
import requests
from hashlib import sha256

def submit():
    global txt_username
    global txt_password
    username = txt_username.get()
    password = txt_password.get()
    password = sha256((username+password).encode()).hexdigest()

    r = requests.post('http://127.0.0.1:8080/register', data={'username': username, 'password': password})
    if r.status_code == 200:
        messagebox.showinfo("Success", "Successfully registered")
    else:
        messagebox.showerror("Error", "Something went wrong")

def run():
    win = tk.Tk()

    win.title("Register")
    win.geometry('800x600')

    textFrame = tk.Frame(win)
    lbl_username = tk.Label(textFrame, text="Username:")
    global txt_username
    txt_username = tk.Entry(textFrame, width=12)
    lbl_password = tk.Label(textFrame, text="Password:")
    global txt_password
    txt_password = tk.Entry(textFrame, show="•", width=12)
    lbl_username.grid(row=0, column=0)
    txt_username.grid(row=0, column=1)
    lbl_password.grid(row=1, column=0)
    txt_password.grid(row=1, column=1)
    textFrame.pack()

    buttonFrame = tk.Frame(win)
    btn_submit = tk.Button(buttonFrame, text="Register", command=submit)
    btn_submit.grid()
    buttonFrame.pack()

    win.mainloop()
