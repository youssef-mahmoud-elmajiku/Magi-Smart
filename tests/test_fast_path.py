"""Tests for Arabic (Egyptian/MSA) and English Fast-Path intent matching."""

import pytest

from magi_brain.orchestrator.fast_path import match_fast_path


@pytest.mark.parametrize(
    ("prompt", "expected_tool", "expected_key", "expected_val"),
    [
        ("افتح كروم", "open_app", "query", "كروم"),
        ("شغّل VS Code", "open_app", "query", "VS Code"),
        ("اقفل نوتباد", "close_app", "app_name", "نوتباد"),
        ("اكتم الصوت", "set_volume", "mute", True),
        ("خلي الصوت 65", "set_volume", "level", 65),
        ("وطي الصوت", "set_volume", "delta", -15),
        ("زود السطوع", "set_brightness", "delta", 15),
        ("خد سكرين شوت", "observe_screen", "include_screenshot", True),
        ("حالة الجهاز", "get_system_status", None, None),
        ("اقفل الشاشة", "power_action", "action", "lock"),
        ("اعمل مجلد جديد باسم تقارير", "create_folder", "path", "~/Desktop/تقارير"),
        ("ابحث في جوجل عن أسعار الذهب", "web_search", "query", "أسعار الذهب"),
        ("دور في الجهاز عن فاتورة", "search_local_files", "query", "فاتورة"),
        ("اكتب أهلا بكم في ماجي", "type_text", "text", "أهلا بكم في ماجي"),
    ],
)
def test_fast_path_single_intents(
    prompt: str, expected_tool: str, expected_key: str | None, expected_val: object
) -> None:
    match = match_fast_path(prompt)
    assert match is not None
    assert match.tool_name == expected_tool
    if expected_key is not None:
        assert match.arguments[expected_key] == expected_val


def test_fast_path_skips_multi_step_prompts() -> None:
    assert match_fast_path("افتح كروم وابحث عن أسعار الدولار وبعدين احفظهم") is None
    assert match_fast_path("open notepad and then write hello") is None
    assert match_fast_path("افتح ملف المشروع واعملي تلخيص") is None


def test_fast_path_plan_creator_media_bluetooth_and_compound() -> None:
    from magi_brain.orchestrator.fast_path import match_fast_path_plan

    creator_ar = match_fast_path_plan("مين اللي عملك؟")
    assert creator_ar is not None and creator_ar.direct_reply
    assert "يوسف محمود" in creator_ar.direct_reply
    assert "ELMajiku Code" in creator_ar.direct_reply

    creator_en = match_fast_path_plan("who created you?")
    assert creator_en is not None and creator_en.direct_reply
    assert "Youssef Mahemoud" in creator_en.direct_reply

    sad_songs = match_fast_path_plan("شغل اغاني حزينة")
    assert sad_songs is not None and len(sad_songs.steps) == 1
    assert sad_songs.steps[0].tool_name == "play_media"
    assert sad_songs.steps[0].arguments["platform"] == "youtube"

    sc = match_fast_path_plan("ابحث في المتصفح على سوند كلود وشغل اغاني حزينة")
    assert sc is not None and len(sc.steps) == 1
    assert sc.steps[0].tool_name == "play_media"
    assert sc.steps[0].arguments["platform"] == "soundcloud"

    bt = match_fast_path_plan("شغل الاغاني عن طريق البلتوث اللي اسمو في البداية BT")
    assert bt is not None and bt.steps[0].tool_name == "set_audio_device"
    assert bt.steps[0].arguments["device_name"].upper() == "BT"

    comp = match_fast_path_plan("افتح كروم وشغل اليوتيوب")
    assert comp is not None and len(comp.steps) == 2
    assert comp.steps[0].tool_name == "open_app"
    assert comp.steps[1].tool_name == "browser_open"
    assert "youtube.com" in comp.steps[1].arguments["url"]


def test_fast_path_polite_prefixes_and_arabic_normalization() -> None:
    from magi_brain.orchestrator.fast_path import match_fast_path_plan

    excel_polite = match_fast_path("لو سمحت ممكن تفتح برنامج الاكسل")
    assert excel_polite is not None
    assert excel_polite.tool_name == "open_app"

    chrome_polite = match_fast_path("من فضلك افتح كروم")
    assert chrome_polite is not None
    assert chrome_polite.tool_name == "open_app"
    assert chrome_polite.arguments["query"] == "كروم"

    ram_colloquial = match_fast_path("مهو استهلك الرام حاله")
    assert ram_colloquial is not None
    assert ram_colloquial.tool_name == "get_system_status"

    taskmgr = match_fast_path("افتح الـ Task Manager")
    assert taskmgr is not None
    assert taskmgr.tool_name == "open_app"
    assert taskmgr.arguments["query"] == "taskmgr"

    taskbar = match_fast_path("افتح ال Taskbar")
    assert taskbar is not None
    assert taskbar.tool_name == "open_app"
    assert taskbar.arguments["query"] == "ms-settings:taskbar"

    multi = match_fast_path_plan("افتح كروم، افتح الاكسل، وافتح مدير المهام")
    assert multi is not None and len(multi.steps) == 3
    assert [s.arguments["query"] for s in multi.steps] == ["كروم", "excel", "taskmgr"]
