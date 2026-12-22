import unreal
if not unreal.SystemLibrary.is_running_commandlet():
    import kotor_fx_listener
    kotor_fx_listener.start()
