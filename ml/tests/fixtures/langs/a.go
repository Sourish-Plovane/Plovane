package main

// Server serves things.
type Server struct {
	name string
}

// Start runs the server.
func (s *Server) Start(port int) error {
	if port == 0 {
		return nil
	}
	return nil
}

func helper[T any](x T) T {
	return x
}
