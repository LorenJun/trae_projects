"""Bounded cleanup for process groups created and owned by this application."""
import os
import signal
import subprocess
import time


def _descendant_groups(pid):
    """Only include session groups led by a process in this owned tree."""
    try:
        rows = subprocess.check_output(
            ["ps", "-axo", "pid=,ppid=,pgid="], text=True, timeout=2)
        table = [tuple(map(int, row.split())) for row in rows.splitlines()]
    except (OSError, ValueError, subprocess.SubprocessError):
        return set()
    descendants = {pid}
    while True:
        expanded = descendants | {p for p, parent, _ in table if parent in descendants}
        if expanded == descendants:
            break
        descendants = expanded
    return {group for p, _, group in table if p in descendants and group in descendants}


def stop_owned_process(process, *, timeout=3):
    """Caller must have created process with start_new_session=True."""
    if getattr(process, "_owned_group_stopped", False):
        return process._owned_cleanup
    errors = []
    groups = {process.pid} | getattr(process, "_owned_descendant_groups", set())
    if os.name == "posix":
        groups |= _descendant_groups(process.pid)
    def signal_group(value):
        for group in groups:
            try:
                os.killpg(group, value)
            except ProcessLookupError:
                pass
            except PermissionError:
                errors.append({"signal": int(value), "group": group,
                               "reason": "process_group_permission_denied"})
    if os.name == "posix":
        signal_group(signal.SIGTERM)
        if errors and process.poll() is None:
            process.terminate()
    elif process.poll() is None:
        process.terminate()
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        pass
    finally:
        # A parent can exit while children still hold pipes or the browser profile.
        if os.name == "posix":
            signal_group(signal.SIGKILL)
        if process.poll() is None:
            process.kill()
        process.wait(timeout=timeout)
        process._owned_group_stopped = True
        process._owned_cleanup = {"status": "signal_denied" if errors else "complete",
                                  "errors": errors, "parent_reaped": True}
    return process._owned_cleanup


def run_owned(command, *, timeout=900, **kwargs):
    """subprocess.run semantics with deadline cleanup covering descendants."""
    if kwargs.pop("capture_output", False):
        if "stdout" in kwargs or "stderr" in kwargs:
            raise ValueError("capture_output cannot be combined with stdout/stderr")
        kwargs.update(stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    process = subprocess.Popen(command, start_new_session=True, **kwargs)
    deadline = time.monotonic() + timeout if timeout is not None else None
    process._owned_descendant_groups = set()
    try:
        try:
            while True:
                if os.name == "posix":
                    process._owned_descendant_groups |= _descendant_groups(process.pid)
                remaining = deadline - time.monotonic() if deadline is not None else None
                try:
                    stdout, stderr = process.communicate(
                        timeout=min(1, max(0, remaining)) if remaining is not None else 1)
                    break
                except subprocess.TimeoutExpired as exc:
                    if deadline is not None and time.monotonic() >= deadline:
                        exc.timeout = timeout
                        raise
        except BaseException as exc:
            exc.owned_cleanup = stop_owned_process(process)
            raise
        cleanup = stop_owned_process(process)
        result = subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
        result.owned_cleanup = cleanup
        return result
    finally:
        for stream in (process.stdin, process.stdout, process.stderr):
            if stream is not None:
                stream.close()
