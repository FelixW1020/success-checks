Looking at this task, I need to check three conditions:
1. The `valve` turning joint is at -90 degrees (±10 degrees tolerance)
2. The `drawer` sliding joint is at least 23 cm (0.23 m) open
3. Neither gripper is holding the `purple_tube`

```python
import math

def success(scene):
    # Check valve angle: -90 degrees ± 10 degrees
    # Convert from radians to degrees for comparison
    valve_angle_degrees = scene["joints"]["valve"] * 180 / math.pi
    valve_ok = abs(valve_angle_degrees - (-90)) <= 10
    
    # Check drawer is open at least 23 cm (0.23 metres)
    drawer_ok = scene["joints"]["drawer"] >= 0.23
    
    # Check purple tube is not held by either gripper
    purple_tube_not_held = (
        scene["grippers"]["left"]["holding"] != "purple_tube" and
        scene["grippers"]["right"]["holding"] != "purple_tube"
    )
    
    return valve_ok and drawer_ok and purple_tube_not_held
```
