"""Local appearance, named style profiles and reading-position schema."""
THEMES=("graphite","gold","night","scarlet","jade","porcelain","sapphire","amethyst","obsidian")
FAMILIES=("system","serif","book")
BACKGROUNDS=("plain","palace","stars","velvet")
DEFAULT_STYLE={"theme":"graphite","font":"normal","width":"normal","cinematic":True,"animate":True,"fontFamily":"system","sceneFont":"serif","glow":True,"background":"plain"}
DEFAULT_VIEW={**DEFAULT_STYLE,"fullscreen":False,"profiles":{}}
DEFAULT_READING={"bottom":True,"message_id":0,"offset":0}

def style(value):
    if not isinstance(value,dict):raise ValueError("Неверные настройки чата.")
    result={}
    for key,allowed in (("theme",THEMES),("font",("small","normal","large")),("width",("narrow","normal","wide")),("fontFamily",FAMILIES),("sceneFont",FAMILIES),("background",BACKGROUNDS)):
        item=value.get(key,DEFAULT_STYLE[key])
        if item not in allowed:raise ValueError("Неверная настройка чата.")
        result[key]=item
    for key in ("cinematic","animate","glow"):
        item=value.get(key,DEFAULT_STYLE[key])
        if type(item) is not bool:raise ValueError("Неверный переключатель чата.")
        result[key]=item
    return result

def view(value):
    result=style(value)
    fullscreen=value.get("fullscreen",False)
    if type(fullscreen) is not bool:raise ValueError("Неверный режим окна.")
    result["fullscreen"]=fullscreen
    profiles=value.get("profiles",{})
    if not isinstance(profiles,dict) or len(profiles)>12:raise ValueError("Можно сохранить до 12 стилей.")
    result["profiles"]={}
    for name,preset in profiles.items():
        if not isinstance(name,str) or not name.strip() or name!=name.strip() or len(name)>36 or any(ord(c)<32 for c in name) or name in ("__proto__","constructor","prototype"):
            raise ValueError("Название профиля: от 1 до 36 символов.")
        result["profiles"][name]=style(preset)
    return result

def reading(value):
    if not isinstance(value,dict):raise ValueError("Неверное место чтения.")
    bottom,mid,offset=value.get("bottom"),value.get("message_id"),value.get("offset")
    if type(bottom) is not bool or type(mid) is not int or not 0<=mid<=2**53-1 or type(offset) is not int or not -250000<=offset<=250000:
        raise ValueError("Неверное место чтения.")
    return {"bottom":bottom,"message_id":mid,"offset":offset}
