# Run in Google Colab with T4 GPU (Runtime -> Change runtime type -> T4 GPU).
# 1) !pip install -q ultralytics
# 2) Unzip your YOLOv8 dataset into /content/dataset (must contain data.yaml)

from ultralytics import YOLO

model = YOLO("yolov8s.pt")
model.train(
    data="/content/dataset/data.yaml",
    epochs=100,
    patience=25,
    imgsz=960,
    batch=8,
    optimizer="AdamW",
    lr0=0.001,
    # Preserve real grain colours (avoid strong HSV distortion or random erasing on tiny grains)
    hsv_h=0.005,
    hsv_s=0.15,
    hsv_v=0.20,
    erasing=0.0,
    mixup=0.0,
    mosaic=0.4,
    close_mosaic=15,
    degrees=15.0,
    fliplr=0.5,
    flipud=0.2,
    max_det=1000,
    name="toor_dal_v2",
)

# Print validation mAP50, recall, precision before downloading runs/detect/toor_dal_v2/weights/best.pt
metrics = model.val(imgsz=960, max_det=1000)
print("Validation metrics:", metrics.results_dict)
