// Offline Windows test transport for the existing Python SBX boundary stub.
package main

import (
	"os"
	"os/exec"
)

func main() {
	args := append([]string{os.Getenv("SBX_TEST_SCRIPT")}, os.Args[1:]...)
	command := exec.Command(os.Getenv("SBX_TEST_PYTHON"), args...)
	command.Stdin, command.Stdout, command.Stderr = os.Stdin, os.Stdout, os.Stderr
	if err := command.Run(); err != nil {
		if exit, ok := err.(*exec.ExitError); ok {
			os.Exit(exit.ExitCode())
		}
		os.Exit(125)
	}
}
