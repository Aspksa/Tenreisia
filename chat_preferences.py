"""Local appearance and reading-position schema."""
DEFAULT_VIEW={"theme":"graphite","font":"normal","width":"normal","cinematic":True,"animate":True,"fullscreen":False}
DEFAULT_READING={"bottom":True,"message_id":0,"offset":0}

def view(value):
    if not isinstance(value,dict):raise ValueError("Неверные настройки чата.")
    result={}
    for key,allowed in (("theme",("graphite","gold","night")),("font",("small","normal","large")),("width",("narrow","normal","wide"))):
        item=value.get(key,DEFAULT_VIEW[key])
        if item not in allowed:raise ValueError("Неверная настройка чата.")
        result[key]=item
    for key in ("cinematic","animate","fullscreen"):
        item=value.get(key,DEFAULT_VIEW[key])
        if type(item) is not bool:raise ValueError("Неверный переключатель чата.")
        result[key]=item
    return result

def reading(value):
    if not isinstance(value,dict):raise ValueError("Неверное место чтения.")
    bottom,mid,offset=value.get("bottom"),value.get("message_id"),value.get("offset")
    if type(bottom) is not bool or type(mid) is not int or not 0<=mid<=2**53-1 or type(offset) is not int or not -250000<=offset<=250000:
        raise ValueError("Неверное место чтения.")
    return {"bottom":bottom,"message_id":mid,"offset":offset}
