package main

import (
	"bufio"
	"encoding/json"
	"fmt"
	"log"
	"os"
)

// ===== MCP 基础协议结构 =====

type Request struct {
	Jsonrpc string          `json:"jsonrpc"`
	ID      any             `json:"id"`
	Method  string          `json:"method"`
	Params  json.RawMessage `json:"params,omitempty"`
}

type Response struct {
	Jsonrpc string    `json:"jsonrpc"`
	ID      any       `json:"id"`
	Result  any       `json:"result,omitempty"`
	Error   *RPCError `json:"error,omitempty"`
}

type RPCError struct {
	Code    int    `json:"code"`
	Message string `json:"message"`
}

// ===== Tool 定义 =====

type Tool struct {
	Name        string `json:"name"`
	Description string `json:"description"`
	InputSchema any    `json:"inputSchema"`
}

func main() {
	// 将日志输出到stderr，避免干扰stdout的JSON-RPC通信
	logFile, err := os.OpenFile("/tmp/mcp-add.log", os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0644)
	if err == nil {
		log.SetOutput(logFile)
		defer logFile.Close()
	} else {
		log.SetOutput(os.Stderr)
	}

	log.Println("=== MCP Server Starting ===")

	scanner := bufio.NewScanner(os.Stdin)
	writer := bufio.NewWriter(os.Stdout)
	defer writer.Flush()

	for scanner.Scan() {
		line := scanner.Bytes()
		log.Printf("Received request: %s", string(line))

		var req Request
		if err := json.Unmarshal(line, &req); err != nil {
			log.Printf("Failed to unmarshal request: %v", err)
			continue
		}

		// 处理通知（没有 id 字段的请求不需要响应）
		if req.ID == nil {
			log.Printf("Received notification: %s (no response needed)", req.Method)
			continue
		}

		resp := handleRequest(req)

		b, _ := json.Marshal(resp)
		log.Printf("Sending response: %s", string(b))
		fmt.Fprintln(writer, string(b))
		writer.Flush()
	}

	if err := scanner.Err(); err != nil {
		log.Printf("Scanner error: %v", err)
	}

	log.Println("=== MCP Server Exiting ===")
}

// ===== MCP 请求处理 =====

func handleRequest(req Request) Response {
	switch req.Method {

	case "initialize":
		// 解析客户端发送的协议版本
		var initParams struct {
			ProtocolVersion string `json:"protocolVersion"`
		}
		json.Unmarshal(req.Params, &initParams)

		return Response{
			Jsonrpc: "2.0",
			ID:      req.ID,
			Result: map[string]any{
				"protocolVersion": initParams.ProtocolVersion, // 返回客户端请求的协议版本
				"serverInfo": map[string]string{
					"name":    "go-mcp-example",
					"version": "1.0.0",
				},
				"capabilities": map[string]any{
					"tools": map[string]any{},
				},
			},
		}

	case "tools/list":
		return Response{
			Jsonrpc: "2.0",
			ID:      req.ID,
			Result: map[string]any{
				"tools": []Tool{
					{
						Name:        "add",
						Description: "Add two numbers",
						InputSchema: map[string]any{
							"type": "object",
							"properties": map[string]any{
								"a": map[string]string{"type": "number"},
								"b": map[string]string{"type": "number"},
							},
							"required": []string{"a", "b"},
						},
					},
				},
			},
		}

	case "tools/call":
		return handleToolCall(req)

	default:
		return errorResponse(req.ID, -32601, "Method not found")
	}
}

func handleToolCall(req Request) Response {
	var params struct {
		Name      string         `json:"name"`
		Arguments map[string]any `json:"arguments"`
	}

	if err := json.Unmarshal(req.Params, &params); err != nil {
		return errorResponse(req.ID, -32602, "Invalid params")
	}

	switch params.Name {
	case "add":
		a, _ := params.Arguments["a"].(float64)
		b, _ := params.Arguments["b"].(float64)

		return Response{
			Jsonrpc: "2.0",
			ID:      req.ID,
			Result: map[string]any{
				"content": []map[string]string{
					{
						"type": "text",
						"text": fmt.Sprintf("Result: %v", a+b),
					},
				},
			},
		}

	default:
		return errorResponse(req.ID, -32601, "Unknown tool")
	}
}

func errorResponse(id any, code int, msg string) Response {
	return Response{
		Jsonrpc: "2.0",
		ID:      id,
		Error: &RPCError{
			Code:    code,
			Message: msg,
		},
	}
}
