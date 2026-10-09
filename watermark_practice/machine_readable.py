from imwatermark import WatermarkEncoder
import cv2

bgr = cv2.imread('original.jpg')
encoder = WatermarkEncoder()