"""Define the light, dark, and grey themes without changing control sizes."""

import re


# Map light theme colors to contrasting colors in the other themes.
THEMES = {
    "light": {},
    "dark": dict(zip(
        ["#172f43", "#f3f6fb", "#163149", "#57687c", "#ffffff", "#8fa5b8",
         "#176b87", "#e4edf4", "#bdcbd6", "#e8eef5", "#d8e8f2", "#c3d9e7",
         "#42586c", "#e3eaf0", "#b4c3cf", "#105770", "#cfdee7", "#354e63",
         "#42566a", "#eef2f6", "#eef4f8", "#102f44", "#cce6f3", "#e2ecf4",
         "#122638", "#e0edf4", "#d7e1ea", "#213e55", "#e2ebf3", "#d4e0e9",
         "#586d80", "#125f80", "#a8b9c8", "#486177"],
        ["#e5eaf0", "#20242b", "#eef3fa", "#b9c3cf", "#292f38", "#657486",
         "#287d98", "#39434f", "#536171", "#353e49", "#455363", "#526479",
         "#aeb8c4", "#303741", "#56616f", "#216b83", "#344752", "#c0cbd6",
         "#afb9c5", "#303640", "#323a45", "#f2f6fa", "#3f6077", "#39434f",
         "#171b21", "#e5eaf0", "#4e5a69", "#d5dfe9", "#343e4a", "#4c5b6c",
         "#aeb9c7", "#79c8eb", "#68788b", "#17202b"])),
    "grey": dict(zip(
        ["#172f43", "#f3f6fb", "#163149", "#57687c", "#ffffff", "#8fa5b8",
         "#176b87", "#e4edf4", "#bdcbd6", "#e8eef5", "#d8e8f2", "#c3d9e7",
         "#42586c", "#e3eaf0", "#b4c3cf", "#105770", "#cfdee7", "#354e63",
         "#42566a", "#eef2f6", "#eef4f8", "#102f44", "#cce6f3", "#e2ecf4",
         "#122638", "#e0edf4", "#d7e1ea", "#213e55", "#e2ebf3", "#d4e0e9",
         "#586d80", "#125f80", "#a8b9c8", "#486177"],
        ["#202020", "#c6c6c6", "#181818", "#454545", "#e3e3e3", "#777777",
         "#555555", "#bcbcbc", "#929292", "#cccccc", "#b9b9b9", "#ababab",
         "#555555", "#c3c3c3", "#969696", "#404040", "#b5b5b5", "#424242",
         "#565656", "#d0d0d0", "#d6d6d6", "#181818", "#bbbbbb", "#c1c1c1",
         "#333333", "#eeeeee", "#909090", "#303030", "#bfbfbf", "#a0a0a0",
         "#505050", "#303030", "#999999", "#666666"])),
}


def stylesheet(base, theme):
    """Replace colors in a single pass and keep primary button text white."""
    colors = THEMES.get(theme, {})
    result = re.sub(r"#[0-9a-fA-F]{6}|\bwhite\b",
                    lambda match: colors.get(match[0].lower(), match[0]), base)
    if theme == "dark":
        result = result.replace("arrow-up.svg", "arrow-up-light.svg").replace("arrow-down.svg", "arrow-down-light.svg")
    # Include the white tab background in the theme.
    return result.replace("background: white;", f"background: {colors.get('#ffffff', '#ffffff')};")
