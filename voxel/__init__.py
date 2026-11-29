try:                                    # должно выполниться до создания окна
    import pyglet
    pyglet.options["shadow_window"] = False
except Exception:                     # логика мира тестируется и без pyglet
    pass
