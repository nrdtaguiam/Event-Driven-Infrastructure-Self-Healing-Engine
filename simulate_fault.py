#!/usr/bin/env python3
import sys
import time
import argparse
import subprocess
import urllib.request
import urllib.error
import json
import re

# ANSI Color definitions
GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
BLUE = "\033[94m"
BOLD = "\033[1m"
CYAN = "\033[96m"
RESET = "\033[0m"

API_URL = "http://localhost:8000/api/v1/alerts"

def run_cmd(cmd, check=True):
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if check and result.returncode != 0:
        raise RuntimeError(f"Command failed: {result.stderr.strip()}")
    return result.stdout.strip()

def check_container_running(name):
    try:
        out = run_cmd(["docker", "ps", "--filter", f"name={name}", "--format", "{{.Names}}"])
        return name in out.split()
    except Exception:
        return False

def verify_interface_up(device, interface):
    try:
        out = run_cmd(["sudo", "docker", "exec", device, "ip", "link", "show", interface], check=False)
        is_up = "state UP" in out or "UP" in out
        if not is_up:
            print(f"{RED}[-] Interface state check failed on {device}:{interface}.{RESET}")
            print(f"    - Link status output:\n{out.strip()}")
        return is_up
    except Exception as e:
        print(f"{RED}[-] Interface state check encountered error: {e}{RESET}")
        return False

def verify_mtu_ignore(device, interface):
    try:
        # Check running config for mtu-ignore
        out_conf = run_cmd(["sudo", "docker", "exec", device, "vtysh", "-c", f"show running-config interface {interface}"], check=False)
        # Check operational ospf interface output
        out_ospf = run_cmd(["sudo", "docker", "exec", device, "vtysh", "-c", f"show ip ospf interface {interface}"], check=False)
        
        has_mtu_ignore = "mtu-ignore" in out_conf.lower()
        has_disabled = "disabled" in out_ospf.lower()
        
        if has_mtu_ignore or has_disabled:
            return True
            
        print(f"{RED}[-] MTU mismatch verification failed on {device}:{interface}.{RESET}")
        print(f"    - Running-config output:\n{out_conf.strip()}")
        print(f"    - OSPF interface output:\n{out_ospf.strip()}")
        return False
    except Exception as e:
        print(f"{RED}[-] MTU verification encountered error: {e}{RESET}")
        return False

def verify_network_type(device, interface, expected_type="point-to-multipoint"):
    try:
        # Check operational OSPF interface output natively
        out_ospf = run_cmd(["sudo", "docker", "exec", device, "vtysh", "-c", f"show ip ospf interface {interface}"], check=False)
        
        is_multipoint = (
            "POINTOMULTIPOINT" in out_ospf or 
            "point-to-multipoint" in out_ospf.lower() or 
            "pointomultipoint" in out_ospf.lower()
        )
        
        if is_multipoint:
            return True
            
        print(f"{RED}[-] Network type verification failed on {device}:{interface}. Expected: {expected_type}{RESET}")
        print(f"    - Output received:\n{out_ospf.strip()}")
        return False
    except Exception as e:
        print(f"{RED}[-] Network type verification encountered error: {e}{RESET}")
        return False

def trigger_webhook(payload):
    data = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(API_URL, data=data, headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req) as res:
            return res.status, json.loads(res.read().decode('utf-8'))
    except urllib.error.URLError as e:
        print(f"{RED}[-] Failed to reach API collector at {API_URL}: {e}{RESET}")
        sys.exit(1)

def print_test_matrix(stages):
    print("\n" + "="*80)
    print(f" {BOLD}{CYAN}SELF-HEALING FLOW VERIFICATION MATRIX{RESET} ")
    print("="*80)
    print(f" {BOLD}{'VERIFICATION STAGE':<35}{RESET} | {BOLD}{'TARGET':<15}{RESET} | {BOLD}{'STATUS':<20}{RESET}")
    print("-"*80)
    for stage, target, status in stages:
        color = GREEN if "PASSED" in status or "SUCCESS" in status else (RED if "FAILED" in status or "ERROR" in status else YELLOW)
        print(f" {stage:<35} | {target:<15} | {color}{status:<20}{RESET}")
    print("="*80 + "\n")

def main():
    parser = argparse.ArgumentParser(description="Automated Fault Injection and Self-Healing Simulator.")
    parser.add_argument(
        "--fault",
        choices=["ospf", "mtu", "drift"],
        default="ospf",
        help="Type of fault to inject (ospf, mtu, drift)"
    )
    args = parser.parse_args()

    # Step 1: Pre-flight checks
    target_device = "r1"
    target_interface = "eth0"
    
    print(f"{BLUE}[*] Performing pre-flight checks on container {target_device}...{RESET}")
    if not check_container_running(target_device):
        print(f"{RED}[-] Error: Container '{target_device}' is not running.{RESET}")
        print(f"{YELLOW}[!] Please ensure your OSPF validator network is active by running 'run_routing_validation.py'.{RESET}")
        sys.exit(1)
    print(f"{GREEN}[+] Container {target_device} is active.{RESET}")

    stages = []

    # Step 2: Inject Fault and Create payload
    if args.fault == "ospf":
        print(f"\n{YELLOW}[!] Injecting OSPF_NBR_DOWN fault (Shutting down {target_device}:{target_interface})...{RESET}")
        # Bring interface DOWN at OS level
        run_cmd(["sudo", "docker", "exec", target_device, "ip", "link", "set", "dev", target_interface, "down"])
        run_cmd(["sudo", "docker", "exec", target_device, "vtysh", "-c", f"configure terminal\ninterface {target_interface}\nshutdown"])
        
        stages.append(("Fault Injection: Interface Down", f"{target_device}:{target_interface}", "SUCCESS (DOWN)"))
        
        payload = {
            "event_type": "OSPF_NBR_DOWN",
            "severity": "CRITICAL",
            "source_device": target_device,
            "interface": target_interface,
            "description": f"OSPF neighbor state machine down. Link {target_interface} is administratively down."
        }
        
    elif args.fault == "mtu":
        print(f"\n{YELLOW}[!] Injecting MTU_MISMATCH fault (Removing mtu-ignore from {target_device}:{target_interface})...{RESET}")
        run_cmd(["sudo", "docker", "exec", target_device, "vtysh", "-c", f"configure terminal\ninterface {target_interface}\nno ip ospf mtu-ignore"])
        
        stages.append(("Fault Injection: MTU Ignore Off", f"{target_device}:{target_interface}", "SUCCESS (DRIFTED)"))
        
        payload = {
            "event_type": "MTU_MISMATCH",
            "severity": "CRITICAL",
            "source_device": target_device,
            "interface": target_interface,
            "description": f"MTU size mismatch detected on interface {target_interface}. Neighbors stuck in exchange."
        }
        
    elif args.fault == "drift":
        print(f"\n{YELLOW}[!] Injecting CONFIG_DRIFT fault (Changing network type on {target_device}:{target_interface})...{RESET}")
        # Drift network type to point-to-point (expected is point-to-multipoint)
        run_cmd(["sudo", "docker", "exec", target_device, "vtysh", "-c", f"configure terminal\ninterface {target_interface}\nip ospf network point-to-point"])
        
        stages.append(("Fault Injection: OSPF Type Drift", f"{target_device}:{target_interface}", "SUCCESS (DRIFTED)"))
        
        payload = {
            "event_type": "CONFIG_DRIFT",
            "severity": "WARNING",
            "source_device": target_device,
            "interface": target_interface,
            "description": f"OSPF network type mismatch. Expected point-to-multipoint but running point-to-point."
        }

    # Step 3: Trigger API webhook
    print(f"{BLUE}[*] Triggering Event Collector webhook API at {API_URL}...{RESET}")
    status_code, response = trigger_webhook(payload)
    if status_code == 202:
        print(f"{GREEN}[+] API Webhook alert accepted. Response: {response}{RESET}")
        stages.append(("API Alert Notification Link", "Webhook POST", "SUCCESS (202 ACCEPTED)"))
    else:
        print(f"{RED}[-] Unexpected API response status: {status_code}{RESET}")
        stages.append(("API Alert Notification Link", "Webhook POST", "FAILED"))
        print_test_matrix(stages)
        sys.exit(1)

    # Step 4: Wait for self-healing remediation to process in background
    wait_time = 8
    print(f"{BLUE}[*] Sleeping 8 seconds to allow asynchronous remediation to execute...{RESET}")
    time.sleep(wait_time)

    # Step 5: Verify recovery state
    print(f"{BLUE}[*] Verifying container state post-remediation...{RESET}")
    recovered = False
    
    if args.fault == "ospf":
        recovered = verify_interface_up(target_device, target_interface)
        status_str = "PASSED" if recovered else "FAILED"
        stages.append(("Self-Healing: Interface Recovery", f"{target_device}:{target_interface}", status_str))
        
    elif args.fault == "mtu":
        recovered = verify_mtu_ignore(target_device, target_interface)
        status_str = "PASSED" if recovered else "FAILED"
        stages.append(("Self-Healing: MTU Config Recovery", f"{target_device}:{target_interface}", status_str))
        
    elif args.fault == "drift":
        recovered = verify_network_type(target_device, target_interface, "point-to-multipoint")
        status_str = "PASSED" if recovered else "FAILED"
        stages.append(("Self-Healing: Network Type Recovery", f"{target_device}:{target_interface}", status_str))

    print_test_matrix(stages)
    sys.exit(0 if recovered else 1)

if __name__ == "__main__":
    main()
