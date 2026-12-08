// openapi-typescript drives the TypeScript 5/6 compiler API, which the native TypeScript 7 package
// no longer exposes. Give it its own TypeScript 6 instead of the project's TypeScript 7 peer.
module.exports = {
	hooks: {
		readPackage(pkg) {
			if (pkg.name === "openapi-typescript") {
				delete pkg.peerDependencies?.typescript;
				pkg.dependencies = { ...pkg.dependencies, typescript: "6.0.3" };
			}
			return pkg;
		},
	},
};
