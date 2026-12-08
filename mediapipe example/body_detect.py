"""使用 Streamlit 與 MediaPipe Tasks 偵測圖片中的人體骨架。"""

from __future__ import annotations

import os
import tempfile
from io import BytesIO
from pathlib import Path
from urllib.request import urlopen

import mediapipe as mp
import numpy as np
import streamlit as st
from PIL import Image, ImageDraw, ImageOps
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision


MODEL_PATH = Path.home() / ".mediapipe" / "pose_landmarker_full.task"
MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
    "pose_landmarker_full/float16/1/pose_landmarker_full.task"
)

# MediaPipe Pose Landmarker 的 33 點人體骨架連線（landmark 索引）。
POSE_CONNECTIONS = (
    (0, 1), (1, 2), (2, 3), (3, 7),
    (0, 4), (4, 5), (5, 6), (6, 8),
    (9, 10),
    (11, 12),
    (11, 13), (13, 15), (15, 17), (15, 19), (15, 21), (17, 19),
    (12, 14), (14, 16), (16, 18), (16, 20), (16, 22), (18, 20),
    (11, 23), (12, 24), (23, 24),
    (23, 25), (25, 27), (27, 29), (29, 31), (27, 31),
    (24, 26), (26, 28), (28, 30), (30, 32), (28, 32),
)


def ensure_model() -> Path:
    """下載並快取 Pose Landmarker 模型。"""
    if MODEL_PATH.is_file() and MODEL_PATH.stat().st_size > 0:
        return MODEL_PATH

    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=MODEL_PATH.parent, suffix=".task", delete=False
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            with urlopen(MODEL_URL, timeout=60) as response:
                while chunk := response.read(1024 * 1024):
                    temporary_file.write(chunk)

        if temporary_path.stat().st_size == 0:
            raise RuntimeError("下載的模型檔案是空的。")
        os.replace(temporary_path, MODEL_PATH)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()

    return MODEL_PATH


@st.cache_resource
def get_pose_landmarker() -> vision.PoseLandmarker:
    """建立並快取新版 MediaPipe Pose Landmarker。"""
    model_path = ensure_model()
    options = vision.PoseLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=str(model_path)),
        running_mode=vision.RunningMode.IMAGE,
        num_poses=1,
        min_pose_detection_confidence=0.5,
        min_pose_presence_confidence=0.5,
    )
    return vision.PoseLandmarker.create_from_options(options)


def draw_pose(image: Image.Image, landmarks: list) -> Image.Image:
    """將偵測到的骨架繪製在圖片上。"""
    output = image.copy()
    draw = ImageDraw.Draw(output)
    width, height = output.size
    line_width = max(2, min(width, height) // 240)
    point_radius = max(3, line_width + 1)

    def visible(index: int) -> bool:
        return getattr(landmarks[index], "visibility", 1.0) >= 0.3

    def position(index: int) -> tuple[int, int]:
        landmark = landmarks[index]
        x = round(landmark.x * (width - 1))
        y = round(landmark.y * (height - 1))
        return (
            max(0, min(width - 1, x)),
            max(0, min(height - 1, y)),
        )

    for start, end in POSE_CONNECTIONS:
        if visible(start) and visible(end):
            draw.line(
                (position(start), position(end)),
                fill=(0, 255, 120),
                width=line_width,
            )

    for index, landmark in enumerate(landmarks):
        if visible(index):
            x, y = position(index)
            draw.ellipse(
                (
                    x - point_radius,
                    y - point_radius,
                    x + point_radius,
                    y + point_radius,
                ),
                fill=(255, 70, 70),
                outline=(255, 255, 255),
                width=max(1, line_width // 2),
            )

    return output


def detect_pose(image: Image.Image) -> tuple[Image.Image, bool]:
    """使用 MediaPipe Tasks 偵測姿勢並回傳疊圖及是否找到人體。"""
    rgb_image = image.convert("RGB")
    mp_image = mp.Image(
        image_format=mp.ImageFormat.SRGB,
        data=np.asarray(rgb_image),
    )
    result = get_pose_landmarker().detect(mp_image)

    if not result.pose_landmarks:
        return rgb_image, False

    return draw_pose(rgb_image, result.pose_landmarks[0]), True


st.set_page_config(page_title="人體骨架偵測", page_icon="🧍", layout="wide")
st.title("人體骨架偵測")
st.write("載入一張圖片，使用 MediaPipe 偵測人體姿勢並顯示骨架。")

if "uploaded_image_bytes" not in st.session_state:
    st.session_state.uploaded_image_bytes = None
    st.session_state.uploaded_image_name = None
if "upload_dialog_id" not in st.session_state:
    st.session_state.upload_dialog_id = 0


@st.dialog("載入圖片")
def image_upload_dialog() -> None:
    uploaded_file = st.file_uploader(
        "選擇一張圖片",
        type=["jpg", "jpeg", "png", "webp"],
        key=f"image_upload_{st.session_state.upload_dialog_id}",
    )
    if uploaded_file is None:
        return

    image_bytes = uploaded_file.getvalue()
    try:
        with Image.open(BytesIO(image_bytes)) as check_image:
            check_image.verify()
    except (OSError, ValueError):
        st.error("無法讀取這張圖片，請改選有效的 JPG、PNG 或 WebP 圖片。")
        return

    st.session_state.uploaded_image_bytes = image_bytes
    st.session_state.uploaded_image_name = uploaded_file.name
    st.rerun()


if st.button("載入圖片", type="primary"):
    st.session_state.upload_dialog_id += 1
    image_upload_dialog()

if st.session_state.uploaded_image_bytes is None:
    st.info("請按「載入圖片」選擇一張圖片。")
else:
    with Image.open(BytesIO(st.session_state.uploaded_image_bytes)) as uploaded_image:
        original_image = ImageOps.exif_transpose(uploaded_image).convert("RGB")

    left_column, right_column = st.columns(2)
    with left_column:
        st.subheader("原始圖片")
        st.image(original_image, caption=st.session_state.uploaded_image_name,
                 use_container_width=True)

    with right_column:
        st.subheader("人體骨架偵測")
        try:
            result_image, pose_found = detect_pose(original_image)
            if pose_found:
                st.image(result_image, caption="MediaPipe 骨架疊圖",
                         use_container_width=True)
            else:
                st.image(original_image, caption="未偵測到人體",
                         use_container_width=True)
                st.info("這張圖片中沒有偵測到人體姿勢。")
        except Exception as error:
            st.image(original_image, use_container_width=True)
            st.error(f"人體骨架偵測失敗：{error}")
