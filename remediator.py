#!/usr/bin/env python3
import subprocess
import time

# ANSI Color definitions
GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
BLUE = "\033[94m"
CYAN = "\033[96m"
RESET = "\033[0m"

def run_cmd(cmd):
    """Executes a command and returns the completed process."""
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

def remediate_ospf_nbr_down(device: str, interface: str) -> bool:
    """Remediates interface and OSPF down state by bringing the interface administrative state up."""
    print(f"{BLUE}[*] Executing OSPF_NBR_DOWN Remediation Playbook on {device} ({interface})...{RESET}")
    
    # 1. Bring up the interface at OS level
    print(f"{BLUE}    - Step 1: Setting Linux interface '{interface}' link state to UP...{RESET}")
    res1 = run_cmd(["docker", "exec", device, "ip", "link", "set", "dev", interface, "up"])
    if res1.returncode != 0:
        print(f"{RED}      [-] Linux command failed: {res1.stderr.strip()}{RESET}")
    else:
        print(f"{GREEN}      [+] Linux interface set to UP.{RESET}")
        
    # 2. Ensure interface is not shutdown inside FRR OSPF config
    print(f"{BLUE}    - Step 2: Clearing administrative shutdown in FRRouting vtysh...{RESET}")
    res2 = run_cmd(["docker", "exec", device, "vtysh", "-c", f"configure terminal\ninterface {interface}\nno shutdown"])
    if res2.returncode != 0:
        print(f"{RED}      [-] FRR command failed: {res2.stderr.strip()}{RESET}")
    else:
        print(f"{GREEN}      [+] FRRouting administrative state set to 'no shutdown'.{RESET}")
        
    if res1.returncode == 0 and res2.returncode == 0:
        print(f"{GREEN}[+] OSPF_NBR_DOWN remediation executed successfully on {device}:{interface}.{RESET}")
        return True
    return False

def heal_mtu_fault(device: str, interface: str) -> bool:
    """Remediates MTU mismatch issues by forcing mtu-ignore behavior under the interface configuration."""
    print(f"{BLUE}[*] Executing MTU_MISMATCH Remediation Playbook on {device} ({interface})...{RESET}")
    
    print(f"{BLUE}    - Step 1: Deploying 'ip ospf mtu-ignore' configuration via container echo pipeline...{RESET}")
    sh_cmd = f"echo -e 'configure terminal\ninterface {interface}\nip ospf mtu-ignore\nend\nwrite memory' | vtysh"
    try:
        res = subprocess.run(
            ["docker", "exec", device, "sh", "-c", sh_cmd],
            capture_output=True,
            text=True,
            check=True
        )
        print(f"{GREEN}[+] MTU_MISMATCH remediation applied successfully to {device}:{interface}.{RESET}")
        if res.stdout:
            print(f"      [vtysh stdout]:\n{res.stdout.strip()}")
        return True
    except subprocess.CalledProcessError as e:
        err_msg = e.stderr.strip() if e.stderr else str(e)
        print(f"{RED}      [-] Failed to apply FRRouting configuration: {err_msg}{RESET}")
        if e.stdout:
            print(f"      [vtysh stdout]:\n{e.stdout.strip()}")
        return False

def heal_drift_fault(device: str, interface: str) -> bool:
    """Remediates configuration drift by restoring interface eth0 back to area 0 and point-to-multipoint type."""
    print(f"{BLUE}[*] Executing CONFIG_DRIFT Remediation Playbook on {device} ({interface})...{RESET}")
    
    print(f"{BLUE}    - Step 1: Deploying restored routing and network type parameters via container echo pipeline...{RESET}")
    sh_cmd = f"echo -e 'configure terminal\ninterface {interface}\nip ospf area 0\nip ospf network point-to-multipoint\nip ospf mtu-ignore\nend\nwrite memory' | vtysh"
    try:
        res = subprocess.run(
            ["docker", "exec", device, "sh", "-c", sh_cmd],
            capture_output=True,
            text=True,
            check=True
        )
        print(f"{GREEN}[+] CONFIG_DRIFT remediation applied successfully to {device}.{RESET}")
        if res.stdout:
            print(f"      [vtysh stdout]:\n{res.stdout.strip()}")
        return True
    except subprocess.CalledProcessError as e:
        err_msg = e.stderr.strip() if e.stderr else str(e)
        print(f"{RED}      [-] CONFIG_DRIFT recovery command failed: {err_msg}{RESET}")
        if e.stdout:
            print(f"      [vtysh stdout]:\n{e.stdout.strip()}")
        return False

def trigger_remediation(event_type: str, device: str, interface: str) -> bool:
    """Entry point dispatching alert types to targeted remediation playbooks."""
    print(f"\n{YELLOW}[!] REMEDIATOR DISPATCHER: Triggering recovery playbook for {event_type} on {device}:{interface}...{RESET}")
    
    # Introduce small delay to simulate processing and let interfaces settle
    time.sleep(1)
    
    if event_type == "OSPF_NBR_DOWN" or event_type == "INTERFACE_DOWN":
        return remediate_ospf_nbr_down(device, interface)
    elif event_type == "MTU_MISMATCH":
        return heal_mtu_fault(device, interface)
    elif event_type == "CONFIG_DRIFT":
        return heal_drift_fault(device, interface)
    else:
        print(f"{RED}[-] Error: No playbook exists for event signature '{event_type}'.{RESET}")
        return False
