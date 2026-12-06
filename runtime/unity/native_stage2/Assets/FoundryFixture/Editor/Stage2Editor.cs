using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.Build.Reporting;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;

namespace FoundryNative
{
    public static class Stage2Editor
    {
        const string Output = "Assets/FoundryFixtureOutput";
        const string ScenePath = Output + "/InspectionConsole.unity";

        [Serializable] sealed class Pose { public float[] position, rotation, scale; }
        [Serializable] sealed class Socket { public string id; public Pose transform; }
        [Serializable] sealed class ArrayValues { public float[] values; }
        [Serializable] sealed class MeshJob
        {
            public string id, model_import;
            public string[] material_slots;
            public float[] vertices;
            public int[] triangles, triangle_slots;
            public ArrayValues[] uvs;
        }
        [Serializable] sealed class ComponentJob
        {
            public string id, mesh, parent, collision;
            public Pose transform;
            public Socket[] sockets;
            public string[] lod_meshes;
        }
        [Serializable] sealed class Parameter { public string name; public float[] value; }
        [Serializable] sealed class Slot { public string id, role, parameter; }
        [Serializable] sealed class Surface
        {
            public string id, profile;
            public Parameter[] parameters;
            public float[] uv_scale;
            public Slot[] textures;
            public string[] unsupported;
        }
        [Serializable] sealed class TextureJob { public string id, path, space; }
        [Serializable] sealed class Interaction { public string kind, component; public float[] delta; }
        [Serializable] sealed class Job
        {
            public string schema, engine, id;
            public Surface[] materials;
            public TextureJob[] textures;
            public MeshJob[] meshes;
            public ComponentJob[] components;
            public Interaction interaction;
        }
        [Serializable] sealed class Evidence
        {
            public string kind = "native", engine = "unity", subject, engine_version, error;
            public bool editor_executed = true, checks_passed, lever_verified;
            public int meshes, components, materials, imports, colliders, lodGroups;
        }

        static void Check(bool condition, string message)
        {
            if (!condition) throw new InvalidOperationException(message);
        }

        static string Project => Path.GetDirectoryName(Application.dataPath);
        static Vector3 Vec(float[] v) => new Vector3(v[0], v[1], v[2]);

        static Job ReadJob()
        {
            var marker = Path.Combine(Project, "FoundryIsolatedJob.json");
            Check(File.Exists(marker), "Expected a Foundry-generated isolated project.");
            var job = JsonUtility.FromJson<Job>(File.ReadAllText(Path.Combine(Project, "Job.json")));
            Check(job.schema == "aaa-foundry/native-editor-payload/1" && job.engine == "unity", "Incompatible Foundry payload.");
            return job;
        }

        static void Apply(Transform t, Pose pose)
        {
            t.SetLocalPositionAndRotation(Vec(pose.position),
                new Quaternion(pose.rotation[0], pose.rotation[1], pose.rotation[2], pose.rotation[3]));
            t.localScale = Vec(pose.scale);
        }

        static Texture2D ImportTexture(TextureJob input, bool normal)
        {
            AssetDatabase.ImportAsset(input.path, ImportAssetOptions.ForceSynchronousImport);
            var importer = AssetImporter.GetAtPath(input.path) as TextureImporter;
            Check(importer != null, "TextureImporter missing for " + input.id);
            importer.textureType = normal ? TextureImporterType.NormalMap : TextureImporterType.Default;
            importer.sRGBTexture = !normal && input.space == "srgb";
            importer.SaveAndReimport();
            var texture = AssetDatabase.LoadAssetAtPath<Texture2D>(input.path);
            Check(texture != null, "Texture did not import: " + input.id);
            return texture;
        }

        static Material CreateMaterial(Surface surface, Dictionary<string, TextureJob> textureByID)
        {
            Check(surface.unsupported.Length == 0, "Unsupported material settings on " + surface.id);
            var pipeline = GraphicsSettings.currentRenderPipeline;
            string expected = surface.profile == "hdrp" ? "HDRenderPipelineAsset" : "UniversalRenderPipelineAsset";
            Check(pipeline != null && pipeline.GetType().Name == expected,
                "Assign the requested " + expected + " in the generated project's Graphics settings.");
            var shader = Shader.Find(surface.profile == "hdrp" ? "HDRP/Lit" : "Universal Render Pipeline/Lit");
            Check(shader != null, "Pipeline shader is unavailable.");
            var material = new Material(shader) { name = surface.id };
            foreach (var p in surface.parameters)
            {
                Check(material.HasProperty(p.name), "Shader property unavailable: " + p.name);
                if (p.value.Length == 1) material.SetFloat(p.name, p.value[0]);
                else
                {
                    material.SetColor(p.name, new Color(p.value[0], p.value[1], p.value[2], 1f));
                    if (p.name == "_EmissionColor" && p.value.Any(value => value > 0f)) material.EnableKeyword("_EMISSION");
                }
            }
            foreach (var slot in surface.textures)
            {
                Check(material.HasProperty(slot.parameter), "Texture slot unavailable: " + slot.parameter);
                bool normal = slot.role == "normal";
                material.SetTexture(slot.parameter, ImportTexture(textureByID[slot.id], normal));
                material.SetTextureScale(slot.parameter, new Vector2(surface.uv_scale[0], surface.uv_scale[1]));
                if (normal) material.EnableKeyword("_NORMALMAP");
                if (slot.role == "emissive") material.EnableKeyword("_EMISSION");
            }
            AssetDatabase.CreateAsset(material, Output + "/" + surface.id + ".mat");
            return material;
        }

        static Mesh CreateMesh(MeshJob row)
        {
            var vectors = new Vector3[row.vertices.Length / 3];
            for (int i = 0; i < vectors.Length; i++)
                vectors[i] = new Vector3(row.vertices[3*i], row.vertices[3*i+1], row.vertices[3*i+2]);
            var mesh = new Mesh { name = row.id, vertices = vectors, subMeshCount = row.material_slots.Length };
            var slots = row.material_slots.Select(_ => new List<int>()).ToArray();
            for (int i = 0; i < row.triangle_slots.Length; i++)
                slots[row.triangle_slots[i]].AddRange(new[] { row.triangles[3*i], row.triangles[3*i+1], row.triangles[3*i+2] });
            for (int i = 0; i < slots.Length; i++) mesh.SetTriangles(slots[i], i);
            for (int i = 0; i < row.uvs.Length; i++)
            {
                var values = row.uvs[i].values;
                var uv = new List<Vector2>();
                for (int n = 0; n < values.Length; n += 2) uv.Add(new Vector2(values[n], values[n+1]));
                mesh.SetUVs(i, uv);
                Check(mesh.GetVertexAttributeDimension((VertexAttribute)((int)VertexAttribute.TexCoord0 + i)) == 2, "Missing UV channel.");
            }
            mesh.RecalculateNormals();
            mesh.RecalculateBounds();
            if (row.uvs.Length > 0) mesh.RecalculateTangents();
            AssetDatabase.CreateAsset(mesh, Output + "/" + row.id + ".asset");
            return mesh;
        }

        static void VerifyImport(MeshJob input, Mesh direct)
        {
            var importer = AssetImporter.GetAtPath(input.model_import) as ModelImporter;
            Check(importer != null, "Missing native ModelImporter for " + input.id);
            importer.globalScale = 1f;
            importer.materialImportMode = ModelImporterMaterialImportMode.None;
            importer.SaveAndReimport();
            var imported = AssetDatabase.LoadAllAssetsAtPath(input.model_import).OfType<Mesh>().Single();
            Vector3 a = direct.bounds.size;
            Vector3 b = imported.bounds.size;
            var x = new[] { a.x, a.y, a.z }.OrderBy(v => v).ToArray();
            var y = new[] { b.x, b.y, b.z }.OrderBy(v => v).ToArray();
            Check(!x.Where((v, i) => Mathf.Abs(v-y[i]) > .001f).Any(), "ModelImporter scale mismatch for " + input.id);
        }

        static MeshRenderer AddVisual(GameObject obj, Mesh mesh, MeshJob spec, Dictionary<string, Material> materials)
        {
            obj.AddComponent<MeshFilter>().sharedMesh = mesh;
            var renderer = obj.AddComponent<MeshRenderer>();
            renderer.sharedMaterials = spec.material_slots.Select(slot => materials[slot]).ToArray();
            Check(renderer.sharedMaterials.Length == mesh.subMeshCount, "Material slot verification failed.");
            return renderer;
        }

        static void Assemble(Job job, Evidence receipt)
        {
            Check(!AssetDatabase.IsValidFolder(Output), "Use a freshly generated project for a first-time fixture run.");
            AssetDatabase.CreateFolder("Assets", "FoundryFixtureOutput");
            PlayerSettings.colorSpace = ColorSpace.Linear;
            var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            var textures = job.textures.ToDictionary(item => item.id);
            var materials = job.materials.ToDictionary(m => m.id, m => CreateMaterial(m, textures));
            var specs = job.meshes.ToDictionary(m => m.id);
            var meshes = job.meshes.ToDictionary(m => m.id, CreateMesh);
            foreach (var row in job.meshes)
            {
                VerifyImport(row, meshes[row.id]);
                receipt.imports++;
            }
            var root = new GameObject(job.id);
            var objects = new Dictionary<string, GameObject>();
            foreach (var item in job.components)
            {
                var obj = new GameObject(item.id);
                var parent = item.parent.Length == 0 ? root : objects[item.parent];
                obj.transform.SetParent(parent.transform, false);
                Apply(obj.transform, item.transform);
                Check(obj.transform.parent == parent.transform &&
                      (obj.transform.localPosition - Vec(item.transform.position)).sqrMagnitude < 1e-10f,
                      "Component hierarchy or position mismatch.");
                var visual = AddVisual(obj, meshes[item.mesh], specs[item.mesh], materials);
                if (item.collision == "box")
                {
                    var box = obj.AddComponent<BoxCollider>();
                    box.size = meshes[item.mesh].bounds.size;
                    box.center = meshes[item.mesh].bounds.center;
                    receipt.colliders++;
                }
                if (item.collision == "convex")
                {
                    var collider = obj.AddComponent<MeshCollider>();
                    collider.sharedMesh = meshes[item.mesh];
                    collider.convex = true;
                    receipt.colliders++;
                }
                var lods = new List<LOD> { new LOD(.48f, new Renderer[] { visual }) };
                foreach (var lower in item.lod_meshes)
                {
                    var child = new GameObject(lower);
                    child.transform.SetParent(obj.transform, false);
                    lods.Add(new LOD(.48f / (lods.Count + 1), new Renderer[] { AddVisual(child, meshes[lower], specs[lower], materials) }));
                }
                if (lods.Count > 1)
                {
                    var group = obj.AddComponent<LODGroup>();
                    group.SetLODs(lods.ToArray());
                    group.RecalculateBounds();
                    receipt.lodGroups++;
                }
                foreach (var socket in item.sockets)
                {
                    var child = new GameObject(socket.id);
                    child.transform.SetParent(obj.transform, false);
                    Apply(child.transform, socket.transform);
                }
                objects.Add(item.id, obj);
            }
            if (job.interaction != null && job.interaction.kind == "toggle_translation")
            {
                var lever = objects[job.interaction.component].AddComponent<ConsoleLever>();
                lever.lever = lever.transform;
                lever.rest = lever.transform.localPosition;
                lever.localTravel = Vec(job.interaction.delta);
                lever.Toggle();
                Check((lever.lever.localPosition - lever.rest - lever.localTravel).sqrMagnitude < 1e-10f, "Lever stop mismatch.");
                lever.Toggle();
                Check((lever.lever.localPosition - lever.rest).sqrMagnitude < 1e-10f, "Lever did not reset.");
                receipt.lever_verified = true;
            }
            Check(PrefabUtility.SaveAsPrefabAssetAndConnect(root, Output + "/" + job.id + ".prefab",
                InteractionMode.AutomatedAction) != null, "Prefab creation failed.");
            var camera = new GameObject("Fixture Camera").AddComponent<Camera>();
            camera.transform.position = new Vector3(2.1f, 1.5f, -2.9f);
            camera.transform.LookAt(new Vector3(0f, .45f, 0f));
            camera.tag = "MainCamera";
            var key = new GameObject("Fixture Key").AddComponent<Light>();
            key.type = LightType.Directional;
            key.transform.rotation = Quaternion.Euler(44f, -35f, 0f);
            Check(EditorSceneManager.SaveScene(scene, ScenePath), "Scene save failed.");
            AssetDatabase.SaveAssets();
            receipt.meshes = meshes.Count;
            receipt.materials = materials.Count;
            receipt.components = objects.Count;
        }

        [MenuItem("Foundry/Run Isolated Fixture Checks")]
        public static void RunChecks()
        {
            var job = ReadJob();
            var receipt = new Evidence { subject = job.id, engine_version = Application.unityVersion };
            try
            {
                Assemble(job, receipt);
                receipt.checks_passed = true;
            }
            catch (Exception ex)
            {
                receipt.error = ex.Message;
                throw;
            }
            finally
            {
                File.WriteAllText(Path.Combine(Project, "NativeEvidence.json"), JsonUtility.ToJson(receipt, true));
            }
        }

        public static void BuildFixture()
        {
            ReadJob();
            Check(File.Exists(Path.Combine(Project, ScenePath)), "Run the fixture checks before building.");
            Check(EditorUserBuildSettings.activeBuildTarget == BuildTarget.StandaloneWindows64, "Select Windows x64 build support.");
            var directory = Path.Combine(Project, "Build");
            Directory.CreateDirectory(directory);
            BuildReport result = BuildPipeline.BuildPlayer(new[] { ScenePath },
                Path.Combine(directory, "InspectionConsole.exe"), BuildTarget.StandaloneWindows64, BuildOptions.None);
            Check(result.summary.result == BuildResult.Succeeded, "Unity build did not succeed.");
        }
    }
}
