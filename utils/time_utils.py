def minutes_to_time(minutes: int) -> str:
    """
    Convert minutes since an epoch (midnight Day 0) to HH:MM string.
    
    Handles:
    - Times beyond 24:00 (e.g., 25:30, 28:15 for midnight crossing)
    - Input validation for negative minutes
    
    Assumptions:
    - Minutes are relative to a notional "midnight Day 0"
    - Times can go past 24:00 to represent journeys crossing midnight
    - Display format preserves >24h times for timeline clarity
    
    Args:
        minutes: Minutes since midnight Day 0 (can be > 1440 for next day)
        
    Returns:
        Formatted string in HH:MM format (hours can be > 23)
        
    Raises:
        ValueError: If minutes is negative
    """
    if minutes < 0:
        raise ValueError(f"Minutes cannot be negative: {minutes}")
    
    hours = minutes // 60
    mins = minutes % 60
    return f"{hours:02d}:{mins:02d}"


def time_to_minutes(time_str: str) -> int:
    """
    Convert HH:MM string to minutes since midnight.
    
    Assumptions:
    - Input format is strictly HH:MM (24-hour format)
    - Hours are 00-23 for input times (birth can't be 25:30)
    - Leading zeros are optional for hours (e.g., "6:00" is valid)
    
    Validation:
    - Raises ValueError for invalid formats
    - Raises ValueError for hours > 23 (invalid clock time)
    - Raises ValueError for minutes > 59
    
    Args:
        time_str: Time string in HH:MM format (24-hour)
        
    Returns:
        Minutes since midnight
        
    Raises:
        ValueError: If format is invalid or values out of range
    """
    if not isinstance(time_str, str) or ':' not in time_str:
        raise ValueError(f"Invalid time format: '{time_str}'. Expected HH:MM")
    
    parts = time_str.split(":")
    if len(parts) != 2:
        raise ValueError(f"Invalid time format: '{time_str}'. Expected HH:MM")
    
    try:
        hours = int(parts[0])
        mins = int(parts[1])
    except ValueError:
        raise ValueError(f"Invalid time format: '{time_str}'. Hours and minutes must be integers")
    
    if hours < 0 or hours > 23:
        raise ValueError(f"Invalid hours: {hours}. Must be 00-23")
    
    if mins < 0 or mins > 59:
        raise ValueError(f"Invalid minutes: {mins}. Must be 00-59")
    
    return hours * 60 + mins