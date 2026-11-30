import os
import platform
import subprocess
import sys
import threading
import time
import serial

SERIAL_PORT = "COM6"      
BAUD_RATE = 115200
READ_TIMEOUT = 0.2


class BridgeTerminal:
    def __init__(self, port: str, baudrate: int) -> None:
        self.port = port
        self.baudrate = baudrate
        self.ser: serial.Serial | None = None
        self.running = threading.Event()
        self.io_lock = threading.Lock()

    def connect(self) -> None:
        self.ser = serial.Serial(
            port=self.port,
            baudrate=self.baudrate,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=READ_TIMEOUT,
        )
        time.sleep(0.2)
        self.ser.reset_input_buffer()
        self.ser.reset_output_buffer()
        self.running.set()

    def close(self) -> None:
        self.running.clear()
        if self.ser and self.ser.is_open:
            self.ser.close()

    def _rx_loop(self) -> None:
        assert self.ser is not None
        while self.running.is_set():
            try:
                if self.ser.in_waiting > 0:
                    raw = self.ser.readline()
                    if raw:
                        msg = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                        with self.io_lock:
                            sys.stdout.write(f"\r\n[STM32] {msg}\n> ")
                            sys.stdout.flush()
            except serial.SerialException as exc:
                with self.io_lock:
                    sys.stdout.write(f"\r\n[ERROR UART] {exc}\n")
                    sys.stdout.flush()
                self.running.clear()
                break
            except Exception:
                time.sleep(0.02)

    def send_to_stm32(self, payload: str) -> None:
        if not self.ser or not self.ser.is_open:
            print("[ERROR] Puerto serial no conectado.")
            return
        line = (payload.strip() + "\n").encode("utf-8")
        with self.io_lock:
            self.ser.write(line)
            self.ser.flush()

    def run_os_command(self, cmd: str) -> None:
        cmd = cmd.strip()
        if not cmd:
            return

        # Permite cambiar de directorio dentro de la sesión de la terminal
        if cmd.startswith("cd "):
            target = os.path.expanduser(cmd[3:].strip().strip('"'))
            try:
                os.chdir(target)
                print(f"[CWD] {os.getcwd()}")
            except OSError as exc:
                print(f"[CD ERROR] {exc}")
            return

        is_windows = platform.system().lower().startswith("win")
        exec_cmd = ["cmd.exe", "/c", cmd] if is_windows else ["/bin/sh", "-c", cmd]

        try:
            proc = subprocess.run(
                exec_cmd,
                capture_output=True,
                text=True,
                timeout=15,
            )
            if proc.stdout:
                print(proc.stdout, end="" if proc.stdout.endswith("\n") else "\n")
            if proc.stderr:
                print(f"[STDERR]\n{proc.stderr}", end="" if proc.stderr.endswith("\n") else "\n")
            print(f"[EXIT CODE] {proc.returncode}")
        except subprocess.TimeoutExpired:
            print("[OS ERROR] El comando excedió el tiempo límite (15s).")
        except Exception as exc:
            print(f"[OS ERROR] {exc}")

    def start(self) -> None:
        try:
            self.connect()
        except serial.SerialException as exc:
            print(f"[FATAL] No se pudo abrir {self.port} @ {self.baudrate}: {exc}")
            sys.exit(1)

        rx_thread = threading.Thread(target=self._rx_loop, daemon=True)
        rx_thread.start()

        print(f"Conectado a {self.port} ({self.baudrate} baudios).")
        print("Comandos: 'os <comando>' para el SO | 'stm <comando>' para STM32 | 'exit' para salir.")

        try:
            while self.running.is_set():
                try:
                    line = input("> ").strip()
                except EOFError:
                    break

                if not line:
                    continue
                if line.lower() in {"exit", "quit"}:
                    break

                if line.startswith("os "):
                    self.run_os_command(line[3:])
                elif line.startswith("stm "):
                    self.send_to_stm32(line[4:])
                else:
                    # Por defecto envía a STM32 si no empieza con 'os '
                    self.send_to_stm32(line)
        except KeyboardInterrupt:
            print("\nInterrupción recibida.")
        finally:
            self.close()
            print("Conexión cerrada.")


if __name__ == "__main__":
    BridgeTerminal(SERIAL_PORT, BAUD_RATE).start()