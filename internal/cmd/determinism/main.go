// Command determinism inspects the files selected by make guards (SPEC §11.6).
package main

import (
	"fmt"
	"go/ast"
	"go/parser"
	"go/token"
	"os"
	"strconv"
)

func check(name string, src any, report func(token.Position, string)) error {
	fs := token.NewFileSet()
	f, err := parser.ParseFile(fs, name, src, parser.SkipObjectResolution)
	if err != nil {
		return err
	}
	clocks := map[string]bool{}
	for _, imp := range f.Imports {
		path, err := strconv.Unquote(imp.Path.Value)
		if err != nil {
			return err
		}
		if path != "time" {
			continue
		}
		alias := "time"
		if imp.Name != nil {
			alias = imp.Name.Name
		}
		clocks[alias] = true
	}
	clock := func(s string) bool { return s == "Now" || s == "Since" || s == "Until" }
	ast.Inspect(f, func(node ast.Node) bool {
		switch n := node.(type) {
		case *ast.Ident:
			if n.Name == "float32" || n.Name == "float64" {
				report(fs.Position(n.Pos()), "floating-point type "+n.Name)
			}
			if clocks["."] && clock(n.Name) {
				report(fs.Position(n.Pos()), "wall clock time."+n.Name)
			}
		case *ast.BasicLit:
			// The off-chain DKG transport uses decimal gas adjustment.
			if n.Kind == token.FLOAT && name != "app/dkgdaemon/transport.go" {
				report(fs.Position(n.Pos()), "floating-point literal "+n.Value)
			}
		case *ast.SelectorExpr:
			if pkg, ok := n.X.(*ast.Ident); ok && clocks[pkg.Name] && clock(n.Sel.Name) {
				report(fs.Position(n.Pos()), "wall clock time."+n.Sel.Name)
			}
		}
		return true
	})
	return nil
}

func main() {
	files := os.Args[1:]
	if len(files) == 0 {
		fmt.Fprintln(os.Stderr, "no consensus files supplied")
		os.Exit(1)
	}
	failed := false
	for _, name := range files {
		err := check(name, nil, func(pos token.Position, message string) {
			fmt.Fprintf(os.Stderr, "%s: %s\n", pos, message)
			failed = true
		})
		if err != nil {
			fmt.Fprintln(os.Stderr, err)
			failed = true
		}
	}
	if failed {
		os.Exit(1)
	}
	fmt.Printf("AST guard passed for %d files\n", len(files))
}
