```python
import math

def success(scene):
    # Rule 1: valve points at its -90 degree mark, within 10 degrees either way.
    # The valve is a turning joint. 0 is zero mark, angle between -pi and pi.
    # -90 degrees is -pi/2 radians. We need the angle to be within 10 degrees (pi/18 radians) of -pi/2.
    valve_angle = scene["joints"]["valve"]
    target_valve_angle = -math.pi / 2
    tolerance = math.pi / 18  # 10 degrees in radians
    if abs(valve_angle - target_valve_angle) > tolerance:
        return False
    
    # Rule 2: drawer is open at least 23 cm.
    # Drawer is a sliding joint with 30 cm of travel. 0 is fully closed.
    drawer_opening = scene["joints"]["drawer"]
    if drawer_opening < 23:  # 23 cm
        return False
    
    # Rule 3: purple_tube has been let go: neither gripper is holding it.
    left_gripper = scene["grippers"]["left"]
    right_gripper = scene["grippers"]["right"]
    if left_gripper["holding"] == "purple_tube" or right_gripper["holding"] == "purple_tube":
        return False
    
    return True
```
