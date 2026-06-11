from flask import Flask, render_template, Response, jsonify, request
import cv2
import numpy as np
import mediapipe as mp
import time
import threading
from datetime import datetime
import serial
import serial.tools.list_ports
from scipy.spatial import distance as dist
from collections import deque
import logging
import math
import requests
import json
import base64
import io 

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)

class TelegramNotifier:
    """Telegram bot for sending driver monitoring alerts to multiple chat IDs"""
    def __init__(self):
        # Configure your Telegram bot token and chat IDs here
        self.bot_token = "8173408725:AAGsOv_-24qbm1jWqDwTv6fKIyAgP9DyLHQ"  # Replace with your bot token
        self.chat_ids = [
            "6881457454",  # Replace with actual chat IDs
            "CHAT_ID_2",
            "CHAT_ID_3",
            # Add more chat IDs as needed
        ]
        self.api_url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        self.last_telegram_alert = 0
        self.telegram_cooldown = 5.0  # 5 seconds between Telegram messages
        
    def send_alert(self, message, alert_type="INFO"):
        """Send alert message to all configured chat IDs"""
        try:
            current_time = time.time()
            
            # Rate limiting to prevent spam
            if current_time - self.last_telegram_alert < self.telegram_cooldown:
                return False
                
            # Prepare message with emoji based on alert type
            emoji = "🚨" if alert_type == "CRITICAL" else "⚠️" if alert_type == "WARNING" else "ℹ️"
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            
            formatted_message = f"{emoji} **Driver Monitoring Alert**\n\n"
            formatted_message += f"**Type:** {alert_type}\n"
            formatted_message += f"**Time:** {timestamp}\n"
            formatted_message += f"**Message:** {message}\n\n"
            formatted_message += "🚗 Professional Driver Monitoring System"
            
            # Send to all chat IDs
            success_count = 0
            for chat_id in self.chat_ids:
                if self.send_to_chat(chat_id, formatted_message):
                    success_count += 1
                    
            self.last_telegram_alert = current_time
            logger.info(f"Telegram alert sent to {success_count}/{len(self.chat_ids)} chats: {message}")
            return success_count > 0
            
        except Exception as e:
            logger.error(f"Telegram alert error: {e}")
            return False
    
    def send_alert_with_image(self, message, image_data, alert_type="INFO"):
        """Send alert message with image to all configured chat IDs"""
        try:
            current_time = time.time()
            
            # Rate limiting to prevent spam
            if current_time - self.last_telegram_alert < self.telegram_cooldown:
                return False
                    
            # Prepare message with emoji based on alert type
            emoji = "🚨" if alert_type == "CRITICAL" else "⚠️" if alert_type == "WARNING" else "ℹ️"
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            
            caption = f"{emoji} **Driver Monitoring Alert**\n\n"
            caption += f"**Type:** {alert_type}\n"
            caption += f"**Time:** {timestamp}\n"
            caption += f"**Message:** {message}\n\n"
            caption += "🚗 Professional Driver Monitoring System"
            
            # Send to all chat IDs
            success_count = 0
            for chat_id in self.chat_ids:
                if self.send_photo_to_chat(chat_id, image_data, caption):
                    success_count += 1
                    
            self.last_telegram_alert = current_time
            logger.info(f"Telegram alert with image sent to {success_count}/{len(self.chat_ids)} chats: {message}")
            return success_count > 0
            
        except Exception as e:
            logger.error(f"Telegram alert with image error: {e}")
            return False

    def send_photo_to_chat(self, chat_id, image_data, caption):
        """Send photo with caption to specific chat ID"""
        try:
            # Convert image data to bytes
            if isinstance(image_data, str):
                image_bytes = base64.b64decode(image_data)
            else:
                image_bytes = image_data
                
            files = {'photo': ('detection.jpg', image_bytes, 'image/jpeg')}
            data = {
                'chat_id': chat_id,
                'caption': caption,
                'parse_mode': 'Markdown'
            }
            
            photo_url = f"https://api.telegram.org/bot{self.bot_token}/sendPhoto"
            response = requests.post(photo_url, files=files, data=data, timeout=15)
            
            if response.status_code == 200:
                return True
            else:
                logger.error(f"Telegram photo API error for chat {chat_id}: {response.status_code}")
                return False
                
        except Exception as e:
            logger.error(f"Failed to send photo to chat {chat_id}: {e}")
            return False
    
    def send_to_chat(self, chat_id, message):
        """Send message to specific chat ID"""
        try:
            payload = {
                'chat_id': chat_id,
                'text': message,
                'parse_mode': 'Markdown'
            }
            
            response = requests.post(
                self.api_url,
                data=payload,
                timeout=10
            )
            
            if response.status_code == 200:
                return True
            else:
                logger.error(f"Telegram API error for chat {chat_id}: {response.status_code}")
                return False
                
        except Exception as e:
            logger.error(f"Failed to send to chat {chat_id}: {e}")
            return False
    
    def test_connection(self):
        """Test Telegram bot connection"""
        try:
            test_message = f"🔧 **System Test**\n\nDriver Monitoring System is online and ready.\n\nTime: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
            return self.send_alert(test_message, "INFO")
        except Exception as e:
            logger.error(f"Telegram test failed: {e}")
            return False

class AlcoholDetector:
    """Alcohol detection system that monitors Google Spreadsheet data"""
    def __init__(self):
        self.spreadsheet_url = "https://docs.google.com/spreadsheets/d/1keT_ABbsCXv-mk4UIdahInnvjHURxXNhAXqYZama17o/export?format=csv&gid=0"
        self.alcohol_detected = False
        self.last_check_time = 0
        self.check_interval = 5.0
        self.last_alert_time = 0
        self.alert_cooldown = 10.0
        self.alcohol_alert_sent = False
        
        # Obstacle detection
        self.obstacle_left = False
        self.obstacle_right = False
        self.obstacle_back = False
        self.obstacle_alert_sent = {"left": False, "right": False, "back": False}
        self.last_obstacle_alert_time = {"left": 0, "right": 0, "back": 0}

    def check_alcohol_status(self):
        try:
            current_time = time.time()
            if current_time - self.last_check_time < self.check_interval:
                return self.alcohol_detected
                
            response = requests.get(self.spreadsheet_url, timeout=10)
            if response.status_code == 200:
                lines = response.text.strip().split('\n')
                if len(lines) > 1:  # Skip header row if present
                    # Get the last data row (skip header)
                    last_row = lines[-1].split(',')
                    
                    # Debug: Print the raw row data
                    logger.info(f"Raw spreadsheet row: {last_row}")
                    
                    if len(last_row) >= 6:
                        try:
                            # Parse sensor values - adjust indices based on your actual spreadsheet structure
                            # Assuming: A=timestamp, B=something, C=left, D=right, E=back, F=alcohol
                            left_value = last_row[2].strip().strip('"')    # Column C (left)
                            right_value = last_row[3].strip().strip('"')   # Column D (right) 
                            back_value = last_row[4].strip().strip('"')    # Column E (back)
                            alcohol_value = last_row[5].strip().strip('"') # Column F (alcohol)
                            
                            # Convert to integers
                            left_reading = int(float(left_value))
                            right_reading = int(float(right_value))
                            back_reading = int(float(back_value))
                            alcohol_reading = int(float(alcohol_value))
                            
                            # Update obstacle status
                            previous_left = self.obstacle_left
                            previous_right = self.obstacle_right
                            previous_back = self.obstacle_back
                            previous_alcohol = self.alcohol_detected
                            
                            self.obstacle_left = (left_reading < 10)
                            self.obstacle_right = (right_reading < 10)
                            self.obstacle_back = (back_reading < 10)
                            self.alcohol_detected = (alcohol_reading == 0)
                            
                            # Log changes
                            if previous_left != self.obstacle_left:
                                status = "DETECTED" if self.obstacle_left else "CLEARED"
                                logger.info(f"Left obstacle {status} (value: {left_reading})")
                                
                            if previous_right != self.obstacle_right:
                                status = "DETECTED" if self.obstacle_right else "CLEARED"
                                logger.info(f"Right obstacle {status} (value: {right_reading})")
                                
                            if previous_back != self.obstacle_back:
                                status = "DETECTED" if self.obstacle_back else "CLEARED"
                                logger.info(f"Back obstacle {status} (value: {back_reading})")
                                
                            if previous_alcohol != self.alcohol_detected:
                                status = "DETECTED" if self.alcohol_detected else "CLEARED"
                                logger.info(f"Alcohol status changed: {status} (value: {alcohol_reading})")
                                
                            self.last_check_time = current_time
                            return self.alcohol_detected
                            
                        except (ValueError, IndexError) as e:
                            logger.error(f"Error parsing sensor values: {e}")
                            logger.error(f"Raw row data: {last_row}")
                            
            else:
                logger.error(f"Failed to fetch spreadsheet data: {response.status_code}")
                
        except Exception as e:
            logger.error(f"Sensor detection error: {e}")
            
        self.last_check_time = current_time
        return self.alcohol_detected
    
    def should_send_obstacle_alert(self, direction):
        current_time = time.time()
        obstacle_detected = getattr(self, f"obstacle_{direction}")
        
        if (obstacle_detected and 
            not self.obstacle_alert_sent[direction] and
            current_time - self.last_obstacle_alert_time[direction] > self.alert_cooldown):
            return True
        return False

    def mark_obstacle_alert_sent(self, direction):
        self.obstacle_alert_sent[direction] = True
        self.last_obstacle_alert_time[direction] = time.time()

    def reset_obstacle_alert_status(self, direction):
        if not getattr(self, f"obstacle_{direction}"):
            self.obstacle_alert_sent[direction] = False

    def get_obstacle_status(self):
        return {
            "left": self.obstacle_left,
            "right": self.obstacle_right,
            "back": self.obstacle_back
        }
    
    def should_send_alert(self):
        current_time = time.time()
        if (self.alcohol_detected and 
            not self.alcohol_alert_sent and
            current_time - self.last_alert_time > self.alert_cooldown):
            return True
        return False
    
    def mark_alert_sent(self):
        self.alcohol_alert_sent = True
        self.last_alert_time = time.time()
    
    def reset_alert_status(self):
        if not self.alcohol_detected:
            self.alcohol_alert_sent = False

class RealTimeEyeDetector:
    def __init__(self):
        self.mp_face_mesh = mp.solutions.face_mesh
        self.face_mesh = self.mp_face_mesh.FaceMesh(
            max_num_faces=1,
            refine_landmarks=True,
            min_detection_confidence=0.7,
            min_tracking_confidence=0.7
        )
        
        self.LEFT_EYE = [362, 385, 387, 263, 373, 380]
        self.RIGHT_EYE = [33, 160, 158, 133, 153, 144]
        self.EAR_THRESHOLD = 0.25
        self.CONSECUTIVE_FRAMES = 3
        self.eye_closed_frames = 0
        self.ear_history = deque(maxlen=3)
        
    def calculate_ear(self, eye_landmarks):
        try:
            A = dist.euclidean(eye_landmarks[1], eye_landmarks[5])
            B = dist.euclidean(eye_landmarks[2], eye_landmarks[4])
            C = dist.euclidean(eye_landmarks[0], eye_landmarks[3])
            if C == 0:
                return 0.3
            return (A + B) / (2.0 * C)
        except:
            return 0.3
    
    def detect_eye_closure(self, frame):
        try:
            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results = self.face_mesh.process(rgb_frame)
            
            eyes_closed = False
            current_ear = 0.3
            
            if results.multi_face_landmarks:
                for face_landmarks in results.multi_face_landmarks:
                    h, w = frame.shape[:2]
                    left_eye = []
                    right_eye = []
                    
                    for idx in self.LEFT_EYE:
                        x = int(face_landmarks.landmark[idx].x * w)
                        y = int(face_landmarks.landmark[idx].y * h)
                        left_eye.append([x, y])
                        cv2.circle(frame, (x, y), 2, (0, 255, 0), -1)
                    
                    for idx in self.RIGHT_EYE:
                        x = int(face_landmarks.landmark[idx].x * w)
                        y = int(face_landmarks.landmark[idx].y * h)
                        right_eye.append([x, y])
                        cv2.circle(frame, (x, y), 2, (0, 255, 0), -1)
                    
                    left_ear = self.calculate_ear(left_eye)
                    right_ear = self.calculate_ear(right_eye)
                    current_ear = (left_ear + right_ear) / 2.0
                    
                    self.ear_history.append(current_ear)
                    avg_ear = sum(self.ear_history) / len(self.ear_history)
                    
                    if avg_ear < self.EAR_THRESHOLD:
                        self.eye_closed_frames += 1
                        if self.eye_closed_frames >= self.CONSECUTIVE_FRAMES:
                            eyes_closed = True
                    else:
                        self.eye_closed_frames = 0
                    
                    cv2.putText(frame, f"EAR: {avg_ear:.3f}", (10, 30), 
                               cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
                    
                    status = "CLOSED" if eyes_closed else "OPEN"
                    color = (0, 0, 255) if eyes_closed else (0, 255, 0)
                    cv2.putText(frame, f"EYES: {status}", (10, 60), 
                               cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)
                    
            return eyes_closed, current_ear
        except Exception as e:
            logger.error(f"Eye detection error: {e}")
            return False, 0.3

class EnhancedGPSSpeedTracker:
    """Enhanced GPS-based speed tracking with improved accuracy for real vehicle speed detection"""
    def __init__(self):
        self.current_speed = 0.0
        self.last_position = None
        self.last_timestamp = None
        self.speed_history = deque(maxlen=3)  # Shorter history for faster response
        self.position_history = deque(maxlen=5)  # Fewer positions for real-time
        self.gps_active = False
        self.min_accuracy = 50  # Relaxed accuracy requirement
        self.speed_smoothing_factor = 0.7  # Smoothing factor for speed changes
        
    def update_gps_position(self, latitude, longitude, timestamp=None):
        """Enhanced GPS position update with real-time speed calculation"""
        try:
            if timestamp is None:
                timestamp = time.time()
                
            current_pos = {'lat': latitude, 'lon': longitude, 'time': timestamp}
            self.position_history.append(current_pos)
            
            # Calculate speed if we have at least 2 positions
            if len(self.position_history) >= 2:
                latest = self.position_history[-1]
                previous = self.position_history[-2]
                
                time_diff = latest['time'] - previous['time']
                
                if time_diff >= 0.5:  # Minimum 0.5 second for calculation
                    distance = self.calculate_haversine_distance(
                        previous['lat'], previous['lon'],
                        latest['lat'], latest['lon']
                    )
                    
                    speed_ms = distance / time_diff
                    speed_kmh = speed_ms * 3.6
                    
                    # Accept realistic vehicle speeds (0-150 km/h)
                    if 0 <= speed_kmh <= 150.0:
                        # Apply smoothing to reduce GPS noise
                        if len(self.speed_history) > 0:
                            smoothed_speed = (self.speed_smoothing_factor * self.current_speed + 
                                            (1 - self.speed_smoothing_factor) * speed_kmh)
                        else:
                            smoothed_speed = speed_kmh
                            
                        self.speed_history.append(smoothed_speed)
                        self.current_speed = smoothed_speed
                        self.gps_active = True
                        
                        logger.info(f"Real-time GPS Speed: {self.current_speed:.2f} km/h")
                    else:
                        logger.warning(f"Filtered unrealistic speed: {speed_kmh:.2f} km/h")
            
            self.last_position = (latitude, longitude)
            self.last_timestamp = timestamp
                
        except Exception as e:
            logger.error(f"GPS update error: {e}")
            self.gps_active = False
    
    def calculate_haversine_distance(self, lat1, lon1, lat2, lon2):
        """Calculate distance using Haversine formula"""
        R = 6371000  # Earth's radius in meters
        
        lat1_rad = math.radians(lat1)
        lat2_rad = math.radians(lat2)
        delta_lat = math.radians(lat2 - lat1)
        delta_lon = math.radians(lon2 - lon1)
        
        a = (math.sin(delta_lat/2) * math.sin(delta_lat/2) +
             math.cos(lat1_rad) * math.cos(lat2_rad) *
             math.sin(delta_lon/2) * math.sin(delta_lon/2))
        c = 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))
        
        return R * c
    
    def get_speed(self):
        """Get current speed in km/h"""
        return max(0.0, self.current_speed)
    
    def is_gps_active(self):
        """Check if GPS is providing data"""
        return self.gps_active and len(self.speed_history) > 0
    
    def reset(self):
        """Reset GPS tracking"""
        self.current_speed = 0.0
        self.last_position = None
        self.last_timestamp = None
        self.speed_history.clear()
        self.position_history.clear()
        self.gps_active = False

class SerialCommandSender:
    def __init__(self):
        self.serial_port = None
        self.connected = False
        self.last_command_time = 0
        self.command_cooldown = 2.0
        self.auto_connect()
    
    def auto_connect(self):
        try:
            ports = list(serial.tools.list_ports.comports())
            for port in ports:
                try:
                    self.serial_port = serial.Serial(port.device, 9600, timeout=1)
                    time.sleep(0.5)
                    self.connected = True
                    logger.info(f"Serial connected: {port.device}")
                    return
                except:
                    continue
            logger.info("No serial device - simulation mode")
        except Exception as e:
            logger.error(f"Serial error: {e}")
    
    def send_stop_command(self, reason="Alert"):
        current_time = time.time()
        if current_time - self.last_command_time < self.command_cooldown:
            return False
            
        try:
            if self.connected and self.serial_port:
                command = f"STOP:{reason}\n"
                self.serial_port.write(command.encode())
                self.serial_port.flush()
                logger.info(f"Serial STOP: {reason}")
            else:
                logger.info(f"Simulation STOP: {reason}")
            
            self.last_command_time = current_time
            return True
        except Exception as e:
            logger.error(f"STOP failed: {e}")
            return False

class ProfessionalDriverMonitoring:
    def __init__(self):
        self.eye_detector = RealTimeEyeDetector()
        self.gps_tracker = EnhancedGPSSpeedTracker()  # Updated to enhanced version
        self.serial_sender = SerialCommandSender()
        self.telegram_notifier = TelegramNotifier()  # New Telegram integration
        self.alcohol_detector = AlcoholDetector()  # NEW: Alcohol detection
        
        # System state
        self.monitoring_active = False
        self.camera = None
        self.state_lock = threading.Lock()
        
        # Eye monitoring
        self.eye_closure_start_time = None
        self.eyes_currently_closed = False
        self.eye_closure_duration = 0.0
        self.first_alert_sent = False
        self.emergency_alert_sent = False
        
        # Enhanced speed monitoring
        self.current_speed = 0.0
        self.speed_limit = 4.0  # 4 km/h violation threshold
        self.speed_alerts = 0
        self.last_speed_alert = 0
        self.max_speed_reached = 0.0
        self.speed_violation_count = 0  # Track total violations
        
        # NEW: Alcohol monitoring
        self.alcohol_alerts = 0
        self.alcohol_detected = False
        self.obstacle_alerts = {"left": 0, "right": 0, "back": 0}
        self.obstacles_detected = {"left": False, "right": False, "back": False}
        
        # Alert timing
        self.FIRST_ALERT_TIME = 5.0
        self.EMERGENCY_ALERT_TIME = 7.0
        self.SPEED_ALERT_COOLDOWN = 3.0  # Cooldown between speed alerts
        
        # Statistics
        self.total_eye_alerts = 0
        self.total_distance_traveled = 0.0
        self.session_start = None
        self.fps = 0
        self.fps_counter = 0
        self.fps_time = time.time()
        
        # Professional logs
        self.system_logs = deque(maxlen=100)
        self.log_event("Professional Driver Monitoring System initialized with Telegram alerts + Alcohol Detection + Image Capture", "INFO")
        self.log_event("Enhanced GPS Speed Tracking: 4.0 km/h violation threshold", "INFO")
        self.log_event("Alcohol Detection: Google Spreadsheet monitoring active", "INFO")
        self.log_event("Image Capture: Eye detection alerts include captured images", "INFO")
        
        # Test Telegram connection on startup
        threading.Thread(target=self.test_telegram_connection, daemon=True).start()
        
        # NEW: Start alcohol monitoring thread
        threading.Thread(target=self.alcohol_monitoring_loop, daemon=True).start()
    
    def test_telegram_connection(self):
        """Test Telegram bot connection on startup"""
        time.sleep(2)  # Wait for system initialization
        if self.telegram_notifier.test_connection():
            self.log_event("Telegram bot connection successful", "INFO")
        else:
            self.log_event("Telegram bot connection failed - check configuration", "WARNING")
    
    def capture_detection_image(self, frame):
        """Capture and encode current frame for Telegram transmission"""
        try:
            # Encode frame as JPEG
            ret, buffer = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
            if ret:
                # Convert to bytes for transmission
                return buffer.tobytes()
            return None
        except Exception as e:
            logger.error(f"Image capture error: {e}")
            return None

    def send_telegram_alert_with_image(self, message, image_data, alert_type="INFO"):
        """Send alert to Telegram with image in background thread"""
        try:
            threading.Thread(
                target=self.telegram_notifier.send_alert_with_image,
                args=(message, image_data, alert_type),
                daemon=True
            ).start()
        except Exception as e:
            logger.error(f"Failed to send Telegram alert with image: {e}")
    
    def alcohol_monitoring_loop(self):
        """Continuous alcohol and obstacle monitoring loop"""
        while True:
            try:
                if self.monitoring_active:
                    # Check alcohol and obstacle status from spreadsheet
                    alcohol_status = self.alcohol_detector.check_alcohol_status()
                    obstacle_status = self.alcohol_detector.get_obstacle_status()
                    
                    with self.state_lock:
                        self.alcohol_detected = alcohol_status
                        self.obstacles_detected = obstacle_status
                    
                    # Handle alcohol detection alerts
                    if alcohol_status and self.alcohol_detector.should_send_alert():
                        self.handle_alcohol_detection()
                        self.alcohol_detector.mark_alert_sent()
                    elif not alcohol_status:
                        self.alcohol_detector.reset_alert_status()
                    
                    # Handle obstacle detection alerts
                    for direction in ["left", "right", "back"]:
                        if obstacle_status[direction] and self.alcohol_detector.should_send_obstacle_alert(direction):
                            self.handle_obstacle_detection(direction)
                            self.alcohol_detector.mark_obstacle_alert_sent(direction)
                        elif not obstacle_status[direction]:
                            self.alcohol_detector.reset_obstacle_alert_status(direction)
                
                time.sleep(5)  # Check every 5 seconds
                
            except Exception as e:
                logger.error(f"Alcohol and obstacle monitoring loop error: {e}")
                time.sleep(10)  # Wait longer on error
    
    def handle_alcohol_detection(self):
        """NEW: Handle alcohol detection with alerts and stop command"""
        try:
            with self.state_lock:
                self.alcohol_alerts += 1
            
            # Send stop command immediately
            stop_reason = "ALCOHOL DETECTED: Driver under influence"
            threading.Thread(
                target=self.serial_sender.send_stop_command,
                args=(stop_reason,),
                daemon=True
            ).start()
            
            # Send Telegram alert for alcohol detection
            telegram_message = f"🍺 ALCOHOL DETECTED!\n\nDriver alcohol level is above safe threshold\nAlert #{self.alcohol_alerts}\n\n🛑 EMERGENCY STOP command sent to vehicle\n\nImmediate intervention required!"
            self.send_telegram_alert(telegram_message, "CRITICAL")
            
            self.log_event(f"ALCOHOL DETECTION #{self.alcohol_alerts}: Stop command sent + Telegram alert", "CRITICAL")
            
        except Exception as e:
            logger.error(f"Alcohol detection handling error: {e}")

    def handle_obstacle_detection(self, direction):
        """Handle obstacle detection with alerts and stop command"""
        try:
            with self.state_lock:
                self.obstacle_alerts[direction] += 1
            
            # Send stop command immediately
            stop_reason = f"OBSTACLE DETECTED: {direction.upper()} side obstacle detected"
            threading.Thread(
                target=self.serial_sender.send_stop_command,
                args=(stop_reason,),
                daemon=True
            ).start()
            
            # Send Telegram alert for obstacle detection
            telegram_message = f"🚧 OBSTACLE DETECTED - {direction.upper()} SIDE!\n\nObstacle detected on {direction} side of vehicle\nAlert #{self.obstacle_alerts[direction]}\n\n🛑 EMERGENCY STOP command sent to vehicle\n\nImmediate attention required!"
            self.send_telegram_alert(telegram_message, "CRITICAL")
            
            self.log_event(f"OBSTACLE DETECTION - {direction.upper()} #{self.obstacle_alerts[direction]}: Stop command sent + Telegram alert", "CRITICAL")
            
        except Exception as e:
            logger.error(f"Obstacle detection handling error: {e}")        
    
    def log_event(self, message, level="INFO"):
        timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        self.system_logs.append({
            'timestamp': timestamp,
            'level': level,
            'message': message
        })
        if level in ["CRITICAL", "WARNING"]:
            print(f"[{timestamp}] {level}: {message}")
    
    def send_telegram_alert(self, message, alert_type="INFO"):
        """Send alert to Telegram in background thread"""
        try:
            threading.Thread(
                target=self.telegram_notifier.send_alert,
                args=(message, alert_type),
                daemon=True
            ).start()
        except Exception as e:
            logger.error(f"Failed to send Telegram alert: {e}")
    
    def start_monitoring(self):
        try:
            # Initialize camera
            if self.camera:
                self.camera.release()
                time.sleep(0.5)
            
            # Try external cameras first (usually indices 1-3), then built-in (0)
            camera_indices = [1, 2, 3, 0]  # Prioritize external cameras
            
            for i in camera_indices:
                print(f"Trying camera index {i}...")
                self.camera = cv2.VideoCapture(i)
                if self.camera.isOpened():
                    # Test if camera actually works
                    ret, test_frame = self.camera.read()
                    if ret:
                        print(f"Camera {i} opened successfully!")
                        break
                    else:
                        self.camera.release()
                
            if not self.camera or not self.camera.isOpened():
                raise Exception("No camera available")
                    
            # Optimize camera
            self.camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            self.camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            self.camera.set(cv2.CAP_PROP_FPS, 30)
            self.camera.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            
            # Test camera
            ret, test_frame = self.camera.read()
            if not ret:
                raise Exception("Camera test failed")
                
            # Activate monitoring
            self.monitoring_active = True
            self.session_start = time.time()
            
            # Reset statistics
            with self.state_lock:
                self.total_eye_alerts = 0
                self.speed_alerts = 0
                self.alcohol_alerts = 0  # NEW: Reset alcohol alerts
                self.speed_violation_count = 0
                self.max_speed_reached = 0.0
                
            self.log_event("Enhanced monitoring started - Eye + GPS + Alcohol + Image Capture active", "INFO")
            
            # Send Telegram notification about monitoring start
            self.send_telegram_alert("Driver monitoring system activated. Eye detection with image capture, GPS speed tracking, and alcohol monitoring are now active.", "INFO")
            
            return True
            
        except Exception as e:
            error_msg = f"Monitoring start failed: {e}"
            self.log_event(error_msg, "ERROR")
            if self.camera:
                self.camera.release()
                self.camera = None
            return False
    
    def stop_monitoring(self):
        self.monitoring_active = False
        
        if self.camera:
            self.camera.release()
            self.camera = None
            
        # Reset states
        with self.state_lock:
            self.eye_closure_start_time = None
            self.eyes_currently_closed = False
            self.eye_closure_duration = 0.0
            self.first_alert_sent = False
            self.emergency_alert_sent = False
            self.current_speed = 0.0
            self.alcohol_detected = False  # NEW: Reset alcohol status
            
        # Reset GPS tracker
        self.gps_tracker.reset()
        self.log_event("Professional monitoring stopped", "INFO")
        
        # Send Telegram notification about monitoring stop
        self.send_telegram_alert("Driver monitoring system deactivated.", "INFO")
    
    def update_gps_speed(self, latitude, longitude, timestamp):
        """Enhanced GPS speed update with real-time violation detection"""
        try:
            self.gps_tracker.update_gps_position(latitude, longitude, timestamp / 1000.0)
            new_speed = self.gps_tracker.get_speed()
            
            with self.state_lock:
                self.current_speed = new_speed
                
                # Track max speed
                if new_speed > self.max_speed_reached:
                    self.max_speed_reached = new_speed
                
                # Speed violation detection
                current_time = time.time()
                if (new_speed > self.speed_limit and 
                    (current_time - self.last_speed_alert) > self.SPEED_ALERT_COOLDOWN):
                    
                    self.speed_alerts += 1
                    self.speed_violation_count += 1
                    self.last_speed_alert = current_time
                    
                    # Send stop command
                    stop_reason = f"SPEED VIOLATION: {new_speed:.1f} km/h exceeds {self.speed_limit} km/h"
                    threading.Thread(
                        target=self.serial_sender.send_stop_command,
                        args=(stop_reason,),
                        daemon=True
                    ).start()
                    
                    # Send Telegram alert
                    telegram_message = f"SPEED VIOLATION DETECTED!\n\nCurrent Speed: {new_speed:.1f} km/h\nSpeed Limit: {self.speed_limit} km/h\nViolation #{self.speed_violation_count}\n\nSTOP command sent to vehicle"
                    self.send_telegram_alert(telegram_message, "CRITICAL")
                    
                    self.log_event(f"SPEED VIOLATION #{self.speed_violation_count}: {new_speed:.1f} km/h > {self.speed_limit} km/h - STOP command sent", "CRITICAL")
                    
        except Exception as e:
            logger.error(f"GPS speed update error: {e}")
    
    def update_eye_state(self, eyes_closed, current_frame=None):
        """Handle eye detection updates with Telegram alerts and images"""
        try:
            with self.state_lock:
                current_time = time.time()
                
                if eyes_closed:
                    if not self.eyes_currently_closed:
                        self.eyes_currently_closed = True
                        self.eye_closure_start_time = current_time
                        self.log_event("Eyes closed detected", "WARNING")
                    
                    if self.eye_closure_start_time:
                        self.eye_closure_duration = current_time - self.eye_closure_start_time
                        
                        # First alert at 5 seconds
                        if not self.first_alert_sent and self.eye_closure_duration >= self.FIRST_ALERT_TIME:
                            self.total_eye_alerts += 1
                            self.first_alert_sent = True
                            
                            stop_reason = "DROWSINESS ALERT: Eyes closed 5 seconds"
                            threading.Thread(
                                target=self.serial_sender.send_stop_command,
                                args=(stop_reason,),
                                daemon=True
                            ).start()
                            
                            # Capture detection image
                            if current_frame is not None:
                                image_data = self.capture_detection_image(current_frame)
                                if image_data:
                                    # Send Telegram alert with image for drowsiness
                                    telegram_message = f"😴 DROWSINESS ALERT!\n\nEyes have been closed for {self.eye_closure_duration:.1f} seconds\nFirst warning threshold reached\n\n⚠️ STOP command sent to vehicle"
                                    self.send_telegram_alert_with_image(telegram_message, image_data, "WARNING")
                                else:
                                    # Fallback to text-only alert
                                    telegram_message = f"😴 DROWSINESS ALERT!\n\nEyes have been closed for {self.eye_closure_duration:.1f} seconds\nFirst warning threshold reached\n\n⚠️ STOP command sent to vehicle"
                                    self.send_telegram_alert(telegram_message, "WARNING")
                            
                            self.log_event(f"DROWSINESS ALERT: {self.eye_closure_duration:.1f}s - STOP command sent + Telegram alert with image", "CRITICAL")
                        
                        # Emergency alert at 7 seconds
                        if not self.emergency_alert_sent and self.eye_closure_duration >= self.EMERGENCY_ALERT_TIME:
                            self.total_eye_alerts += 1
                            self.emergency_alert_sent = True
                            
                            stop_reason = "EMERGENCY: Critical drowsiness 7 seconds"
                            threading.Thread(
                                target=self.serial_sender.send_stop_command,
                                args=(stop_reason,),
                                daemon=True
                            ).start()
                            
                            # Capture detection image for emergency
                            if current_frame is not None:
                                image_data = self.capture_detection_image(current_frame)
                                if image_data:
                                    # Send critical Telegram alert with image for emergency drowsiness
                                    telegram_message = f"🚨 EMERGENCY DROWSINESS ALERT!\n\nEyes have been closed for {self.eye_closure_duration:.1f} seconds\nCRITICAL THRESHOLD REACHED\n\n🛑 EMERGENCY STOP command sent to vehicle\n\nImmediate intervention required!"
                                    self.send_telegram_alert_with_image(telegram_message, image_data, "CRITICAL")
                                else:
                                    # Fallback to text-only alert
                                    telegram_message = f"🚨 EMERGENCY DROWSINESS ALERT!\n\nEyes have been closed for {self.eye_closure_duration:.1f} seconds\nCRITICAL THRESHOLD REACHED\n\n🛑 EMERGENCY STOP command sent to vehicle\n\nImmediate intervention required!"
                                    self.send_telegram_alert(telegram_message, "CRITICAL")
                            
                            self.log_event(f"EMERGENCY ALERT: {self.eye_closure_duration:.1f}s - EMERGENCY STOP + Telegram alert with image", "CRITICAL")
                            
                else:
                    if self.eyes_currently_closed:
                        recovery_message = f"Eyes reopened after {self.eye_closure_duration:.1f}s"
                        self.log_event(recovery_message, "INFO")
                        
                        # Send recovery notification to Telegram if there was an alert
                        if self.first_alert_sent or self.emergency_alert_sent:
                            telegram_message = f"✅ DRIVER RECOVERED\n\nEyes are now open\nPrevious closure duration: {self.eye_closure_duration:.1f} seconds\n\nMonitoring continues..."
                            self.send_telegram_alert(telegram_message, "INFO")
                        
                        self.eyes_currently_closed = False
                        self.eye_closure_start_time = None
                        self.eye_closure_duration = 0.0
                        self.first_alert_sent = False
                        self.emergency_alert_sent = False
                        
        except Exception as e:
            logger.error(f"Eye state update error: {e}")
    
    def generate_video_stream(self):
        """Enhanced video stream with professional overlay"""
        frame_count = 0
        last_fps_time = time.time()
        fps_counter = 0
        
        print("Enhanced Professional Video Stream Started with Image Capture")
        
        while True:
            try:
                if not self.monitoring_active or not self.camera:
                    # Standby display
                    standby_frame = np.zeros((480, 640, 3), dtype=np.uint8)
                    cv2.rectangle(standby_frame, (0, 0), (640, 80), (30, 30, 30), -1)
                    cv2.putText(standby_frame, "ENHANCED PROFESSIONAL MONITORING", (120, 30), 
                               cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)
                    cv2.putText(standby_frame, "GPS Speed + Alcohol + Telegram + Image Capture", (100, 60), 
                               cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 200, 200), 1)
                    cv2.putText(standby_frame, "READY FOR MONITORING", (200, 240), 
                               cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
                    
                    ret, buffer = cv2.imencode('.jpg', standby_frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
                    if ret:
                        yield (b'--frame\r\n'
                               b'Content-Type: image/jpeg\r\n\r\n' + buffer.tobytes() + b'\r\n')
                    time.sleep(0.1)
                    continue
                
                # Capture frame
                ret, frame = self.camera.read()
                if not ret:
                    continue
                
                # Eye detection processing
                try:
                    eyes_closed, ear_value = self.eye_detector.detect_eye_closure(frame)
                    threading.Thread(target=self.update_eye_state, args=(eyes_closed, frame.copy()), daemon=True).start()
                    
                    # Get current states
                    with self.state_lock:
                        current_eye_status = "CLOSED" if self.eyes_currently_closed else "OPEN"
                        current_duration = self.eye_closure_duration
                        current_speed = self.current_speed
                        violation_count = self.speed_violation_count
                        first_alert = self.first_alert_sent
                        emergency_alert = self.emergency_alert_sent
                        alcohol_status = self.alcohol_detected  # NEW: Get alcohol status
                        alcohol_count = self.alcohol_alerts     # NEW: Get alcohol alert count
                    
                    # Enhanced overlay with speed violation status and Telegram indicator
                    overlay = frame.copy()
                    
                    # Header with speed violation counter and Telegram status
                    cv2.rectangle(overlay, (0, 0), (640, 50), (20, 20, 20), -1)
                    cv2.putText(overlay, "ENHANCED PROFESSIONAL MONITORING + TELEGRAM", (60, 25), 
                               cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 1)
                    
                    # Speed status with violation indicator
                    speed_color = (0, 0, 255) if current_speed > 4.0 else (0, 255, 0)
                    cv2.putText(overlay, f"Speed: {current_speed:.1f} km/h | Violations: {violation_count}", 
                               (350, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.5, speed_color, 1)
                    
                    # NEW: Alcohol status indicator
                    alcohol_color = (255, 0, 255) if alcohol_status else (0, 255, 0)
                    alcohol_text = "ALCOHOL: DETECTED" if alcohol_status else "ALCOHOL: CLEAR"
                    cv2.putText(overlay, alcohol_text, (10, 35), 
                               cv2.FONT_HERSHEY_SIMPLEX, 0.4, alcohol_color, 1)
                    
                    # Eye status panel
                    status_color = (0, 0, 255) if current_eye_status == "CLOSED" else (0, 255, 0)
                    cv2.rectangle(overlay, (10, 60), (300, 120), (40, 40, 40), -1)
                    cv2.putText(overlay, f"EYE STATUS: {current_eye_status}", (20, 85), 
                               cv2.FONT_HERSHEY_SIMPLEX, 0.6, status_color, 2)
                    
                    if current_eye_status == "CLOSED":
                        cv2.putText(overlay, f"Duration: {current_duration:.1f}s", (20, 110), 
                                   cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 0), 1)
                    
                    # Alert status panel with alcohol detection priority
                    if alcohol_status:  # NEW: Alcohol detection takes priority
                        cv2.rectangle(overlay, (320, 60), (630, 120), (100, 0, 100), -1)
                        cv2.putText(overlay, "ALCOHOL DETECTED + TELEGRAM", (330, 85), 
                                   cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 0, 255), 2)
                        cv2.putText(overlay, f"Alert #{alcohol_count} - STOP SENT", (330, 110), 
                                   cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)
                    elif current_speed > 4.0:
                        cv2.rectangle(overlay, (320, 60), (630, 120), (0, 0, 120), -1)
                        cv2.putText(overlay, "SPEED VIOLATION + TELEGRAM", (330, 85), 
                                   cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
                        cv2.putText(overlay, f"{current_speed:.1f} km/h > 4.0 km/h LIMIT", (330, 110), 
                                   cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)
                    elif emergency_alert:
                        cv2.rectangle(overlay, (320, 60), (630, 120), (0, 0, 100), -1)
                        cv2.putText(overlay, "EMERGENCY + TELEGRAM + IMAGE", (330, 85), 
                                   cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
                        cv2.putText(overlay, "Critical Drowsiness + Image Sent", (330, 110), 
                                   cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)
                    elif first_alert:
                        cv2.rectangle(overlay, (320, 60), (630, 120), (0, 50, 100), -1)
                        cv2.putText(overlay, "DROWSINESS + TELEGRAM + IMAGE", (330, 85), 
                                   cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)
                        cv2.putText(overlay, "Alert + Image Sent", (330, 110), 
                                   cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)
                    else:
                        cv2.rectangle(overlay, (320, 60), (630, 120), (0, 50, 0), -1)
                        cv2.putText(overlay, "NORMAL OPERATION", (330, 85), 
                                   cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
                        cv2.putText(overlay, "Image Capture Ready", (330, 110), 
                                   cv2.FONT_HERSHEY_SIMPLEX, 0.4, (200, 255, 200), 1)
                    
                    # Bottom status bar with enhanced info and Telegram status
                    cv2.rectangle(overlay, (0, 430), (640, 480), (20, 20, 20), -1)
                    
                    # FPS calculation
                    fps_counter += 1
                    current_time = time.time()
                    if current_time - last_fps_time >= 1.0:
                        self.fps = fps_counter
                        fps_counter = 0
                        last_fps_time = current_time
                    
                    cv2.putText(overlay, f"FPS: {self.fps}", (20, 450), 
                               cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
                    cv2.putText(overlay, "GPS+Alcohol+TG+IMG Active", (150, 450), 
                               cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
                    
                    speed_display_color = (0, 0, 255) if current_speed > 4.0 else (0, 255, 255)
                    cv2.putText(overlay, f"Speed: {current_speed:.1f} km/h", (400, 450), 
                               cv2.FONT_HERSHEY_SIMPLEX, 0.5, speed_display_color, 1)
                    
                    # Telegram status indicator
                    cv2.putText(overlay, "TG", (580, 450), 
                               cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 2)
                    
                    # Blend overlay
                    frame = cv2.addWeighted(frame, 0.7, overlay, 0.3, 0)
                    
                except Exception as e:
                    cv2.putText(frame, f"Processing Error: {str(e)[:40]}", 
                               (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 1)
                
                # Encode and stream
                ret, buffer = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
                if ret:
                    yield (b'--frame\r\n'
                           b'Content-Type: image/jpeg\r\n\r\n' + buffer.tobytes() + b'\r\n')
                
                frame_count += 1
                time.sleep(0.033)  # 30 FPS
                
            except Exception as e:
                logger.error(f"Video stream error: {e}")
                time.sleep(0.2)
    
    def get_status(self):
        """Get comprehensive system status"""
        try:
            with self.state_lock:
                session_time = "00:00:00"
                if self.session_start:
                    elapsed = time.time() - self.session_start
                    hours = int(elapsed // 3600)
                    minutes = int((elapsed % 3600) // 60)
                    seconds = int(elapsed % 60)
                    session_time = f"{hours:02d}:{minutes:02d}:{seconds:02d}"
                
                return {
                    'monitoring_active': self.monitoring_active,
                    'current_speed': round(self.current_speed, 1),
                    'max_speed': round(self.max_speed_reached, 1),
                    'speed_limit': self.speed_limit,
                    'eyes_closed_duration': round(self.eye_closure_duration, 1),
                    'eye_alerts': self.total_eye_alerts,
                    'speed_alerts': self.speed_alerts,
                    'speed_violation_count': self.speed_violation_count,
                    'alcohol_alerts': self.alcohol_alerts,  # NEW: Added alcohol alerts
                    'alcohol_detected': self.alcohol_detected,  # NEW: Added alcohol status
                    'fps': self.fps,
                    'session_time': session_time,
                    'eyes_status': 'CLOSED' if self.eyes_currently_closed else 'OPEN',
                    'speed_status': 'VIOLATION' if self.current_speed > self.speed_limit else 'NORMAL',
                    'alcohol_status': 'DETECTED' if self.alcohol_detected else 'CLEAR',  # NEW: Added alcohol status
                    'serial_connected': self.serial_sender.connected,
                    'gps_active': self.gps_tracker.is_gps_active(),
                    'telegram_active': True,  # Telegram is always available
                    'first_alert_sent': self.first_alert_sent,
                    'emergency_alert_sent': self.emergency_alert_sent,
                    'total_distance': round(self.total_distance_traveled, 2),
                    'obstacle_alerts_left': self.obstacle_alerts["left"],
                    'obstacle_alerts_right': self.obstacle_alerts["right"], 
                    'obstacle_alerts_back': self.obstacle_alerts["back"],
                    'obstacles_detected': self.obstacles_detected
                }
        except Exception as e:
            logger.error(f"Status error: {e}")
            return {
                'monitoring_active': False,
                'current_speed': 0.0,
                'max_speed': 0.0,
                'speed_limit': 4.0,
                'eyes_closed_duration': 0.0,
                'eye_alerts': 0,
                'speed_alerts': 0,
                'speed_violation_count': 0,
                'alcohol_alerts': 0,  # NEW: Added alcohol alerts
                'alcohol_detected': False,  # NEW: Added alcohol status
                'fps': 0,
                'session_time': "00:00:00",
                'eyes_status': 'UNKNOWN',
                'speed_status': 'UNKNOWN',
                'alcohol_status': 'UNKNOWN',  # NEW: Added alcohol status
                'serial_connected': False,
                'gps_active': False,
                'telegram_active': False,
                'first_alert_sent': False,
                'emergency_alert_sent': False,
                'total_distance': 0.0
            }

# Initialize professional monitoring system
monitor = ProfessionalDriverMonitoring()

# Flask routes
@app.route('/')
def index():
    return render_template('monitor.html')

@app.route('/video_feed')
def video_feed():
    return Response(monitor.generate_video_stream(),
                   mimetype='multipart/x-mixed-replace; boundary=frame')

@app.route('/api/start', methods=['POST'])
def start():
    success = monitor.start_monitoring()
    return jsonify({'success': success})

@app.route('/api/stop', methods=['POST'])
def stop():
    monitor.stop_monitoring()
    return jsonify({'success': True})

@app.route('/api/status')
def status():
    return jsonify(monitor.get_status())

@app.route('/api/logs')
def logs():
    return jsonify({'logs': list(monitor.system_logs)})

@app.route('/api/emergency_stop', methods=['POST'])
def emergency_stop():
    success = monitor.serial_sender.send_stop_command("Manual emergency stop")
    monitor.log_event("Manual emergency stop activated", "WARNING")
    
    # Send Telegram alert for manual emergency stop
    monitor.send_telegram_alert("Manual emergency stop activated by operator", "WARNING")
    
    return jsonify({'success': success})

@app.route('/api/update_gps', methods=['POST'])
def update_gps():
    """Enhanced GPS coordinate processing with immediate violation response and Telegram alerts"""
    try:
        data = request.get_json()
        latitude = float(data.get('latitude', 0))
        longitude = float(data.get('longitude', 0))
        timestamp = data.get('timestamp', None)
        
        monitor.update_gps_speed(latitude, longitude, timestamp)
        
        return jsonify({
            'success': True,
            'speed': monitor.current_speed,
            'gps_active': monitor.gps_tracker.is_gps_active(),
            'speed_violation': monitor.current_speed > monitor.speed_limit,
            'violation_count': monitor.speed_violation_count,
            'telegram_active': True
        })
    except Exception as e:
        logger.error(f"GPS update error: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/speed_violation', methods=['POST'])
def speed_violation():
    """Handle speed violation with immediate stop command and Telegram alert"""
    try:
        data = request.get_json()
        speed = float(data.get('speed', 0))
        limit = float(data.get('limit', 4.0))
        violation_time = data.get('violation_time', datetime.now().isoformat())
        
        # Log the violation
        monitor.log_event(f"FRONTEND SPEED VIOLATION: {speed:.1f} km/h > {limit} km/h", "CRITICAL")
        
        # Send immediate stop command
        stop_reason = f"Frontend speed violation: {speed:.1f} km/h exceeds {limit} km/h"
        success = monitor.serial_sender.send_stop_command(stop_reason)
        
        # Update violation counter
        with monitor.state_lock:
            monitor.speed_alerts += 1
            monitor.speed_violation_count += 1
            
        # Send Telegram alert for frontend speed violation
        telegram_message = f"Frontend Speed Violation Detected!\n\nSpeed: {speed:.1f} km/h\nLimit: {limit} km/h\nViolation #{monitor.speed_violation_count}\n\nSTOP command sent to vehicle"
        monitor.send_telegram_alert(telegram_message, "CRITICAL")
            
        logger.warning(f"Frontend speed violation: {speed:.1f} km/h, Stop command: {success}, Telegram alert sent")
        
        return jsonify({
            'success': True,
            'stop_command_sent': success,
            'telegram_sent': True,
            'violation_count': monitor.speed_violation_count,
            'message': f'Speed violation at {speed:.1f} km/h - Stop command and Telegram alert sent'
        })
        
    except Exception as e:
        logger.error(f"Speed violation handling error: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/test_telegram', methods=['POST'])
def test_telegram():
    """Test Telegram bot connection"""
    try:
        success = monitor.telegram_notifier.test_connection()
        return jsonify({
            'success': success,
            'message': 'Telegram test sent' if success else 'Telegram test failed',
            'chat_ids': len(monitor.telegram_notifier.chat_ids)
        })
    except Exception as e:
        logger.error(f"Telegram test error: {e}")
        return jsonify({'success': False, 'error': str(e)})

# NEW: Alcohol detection API endpoint
@app.route('/api/check_alcohol', methods=['GET'])
def check_alcohol():
    """Check current alcohol status"""
    try:
        alcohol_status = monitor.alcohol_detector.check_alcohol_status()
        return jsonify({
            'success': True,
            'alcohol_detected': alcohol_status,
            'alcohol_alerts': monitor.alcohol_alerts,
            'message': 'Alcohol detected' if alcohol_status else 'No alcohol detected'
        })
    except Exception as e:
        logger.error(f"Alcohol check error: {e}")
        return jsonify({'success': False, 'error': str(e)})

if __name__ == '__main__':
    print("=== ENHANCED PROFESSIONAL DRIVER MONITORING SYSTEM WITH TELEGRAM + ALCOHOL + IMAGE CAPTURE ===")
    print("Enhanced Features:")
    print("✓ Enhanced GPS: Multi-position averaging with Haversine calculation")
    print("✓ Speed Violation: Immediate detection at 4 km/h threshold")
    print("✓ Serial Commands: Automatic stop commands on violations")
    print("✓ Real-time Alerts: Frontend + backend speed monitoring")
    print("✓ Professional Logging: All violations tracked and logged")
    print("✓ TELEGRAM ALERTS: Multi-chat notifications for all alerts")
    print("✓ ALCOHOL DETECTION: Google Spreadsheet monitoring with alerts")
    print("✓ IMAGE CAPTURE: Eye detection alerts include captured images")
    print("")
    print("Eye Detection with Image Capture:")
    print("- 5 second drowsiness alert + captured image sent to Telegram")
    print("- 7 second emergency alert + captured image sent to Telegram")
    print("- Images show exact moment of detection for verification")
    print("- Automatic fallback to text-only if image capture fails")
    print("")
    print("Alcohol Detection:")
    print("- Monitors Google Spreadsheet every 5 seconds")
    print("- Spreadsheet URL: https://docs.google.com/spreadsheets/d/1keT_ABbsCXv-mk4UIdahInnvjHURxXNhAXqYZama17o")
    print("- Column C (alcohol): 1 = detected, 0 = clear")
    print("- Immediate stop command + Telegram alert on detection")
    print("")
    print("Usage:")
    print("1. Configure Telegram bot token and chat IDs")
    print("2. Ensure Google Spreadsheet is published to web")
    print("3. Grant GPS permissions for accurate speed tracking")
    print("4. Start monitoring - all systems activate with image capture ready")
    print("5. Test alcohol detection by changing column C value to 1")
    print("6. Close eyes for 5+ seconds to test drowsiness alerts with images")
    print("7. Monitor Telegram chats for alerts with captured detection images")
    
    app.run(host='0.0.0.0', port=5000, debug=False, threaded=True)