def get(name):
    if name == "openai":
        from . import openai_images
        return openai_images.generate
    if name == "mock":
        from . import mock
        return mock.generate
    raise ValueError(f"unknown image provider '{name}' (openai | mock)")
