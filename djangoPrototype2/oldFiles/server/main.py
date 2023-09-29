from aiohttp import web
import sqlite3

db = sqlite3.connect("sqlite.db")

routes = web.RouteTableDef()

@routes.post('/login')
async def login(request : web.Request):
    data = await request.post()
    for param in ('username', 'password'):
        if not param in data:
            return web.Response(status=400, reason=(param + " is required"))
    cur = db.cursor()
    cur.execute("SELECT * FROM users WHERE username = ? AND password = ?;", (data['username'], data['password']))
    res = cur.fetchall()
    cur.close()
    if len(res) > 0:
        return web.Response(text=str(res[0][0]))
    else:
        return web.Response(status=403, reason="Wrong username or password")

@routes.post('/register')
async def register(request : web.Request):
    data = await request.post()
    for param in ('username', 'password'):
        if not param in data:
            return web.Response(status=400, reason=(param + " is required"))
    cur = db.cursor()
    cur.execute("INSERT INTO users (username, password) Values (?, ?);", (data['username'], data['password']))
    res = cur.fetchall()
    cur.close()
    db.commit()
    return web.Response(text="Success")

@routes.get('/{name}')
async def handle(request):
    name = request.match_info['name']
    text = str(type(request))
    return web.Response(text=text)

app = web.Application()
app.add_routes(routes)

if __name__ == '__main__':
    web.run_app(app)
