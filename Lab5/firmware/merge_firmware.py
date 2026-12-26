"""Об'єднує завантажувач, таблицю розділів і програму в один образ для Wokwi."""

Import("env")  # noqa: F821


def merge(source, target, env):
    images = [part for pair in env["FLASH_EXTRA_IMAGES"] for part in pair]
    env.Execute(
        " ".join(
            ['"$PYTHONEXE"', '"$OBJCOPY"', "--chip", "$BOARD_MCU", "merge_bin"]
            + ["-o", '"$BUILD_DIR/merged.bin"', "--flash_mode", "dio"]
            + ["--flash_size", "4MB"]
            + [f'"{part}"' for part in images]
            + ["$ESP32_APP_OFFSET", '"$BUILD_DIR/${PROGNAME}.bin"']
        )
    )


env.AddPostAction("$BUILD_DIR/${PROGNAME}.bin", merge)  # noqa: F821
