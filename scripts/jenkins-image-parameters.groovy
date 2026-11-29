import jenkins.model.Jenkins
import hudson.model.*
import java.util.concurrent.TimeUnit
import jenkins.util.Timer
import groovy.json.JsonOutput

// Job parameters are managed here and can be edited in the Jenkins UI.
// Refresh IMAGE_TAG from the Docker daemon on db01-builder every 30 seconds.
def j = Jenkins.get()
def job = j.getItemByFullName('kube-ops-ai')
if (job == null) { throw new IllegalStateException('Job kube-ops-ai not found') }
def naturalCompare = { String a, String b ->
    def x = (a =~ /\d+|\D+/).collect { it.toString() }
    def y = (b =~ /\d+|\D+/).collect { it.toString() }
    for (int i = 0; i < Math.min(x.size(), y.size()); i++) {
        def left = x[i]
        def right = y[i]
        int value
        if (left ==~ /\d+/ && right ==~ /\d+/) {
            value = new BigInteger(left).compareTo(new BigInteger(right))
        } else {
            value = left.compareTo(right)
        }
        if (value != 0) { return value }
    }
    return x.size() <=> y.size() ?: a.compareTo(b)
}
def updateChoices = { List tags ->
    def sorted = tags.findAll { it ==~ /[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}/ }.unique().sort(naturalCompare)
    def choices = ['BUILD_NEW'] + sorted
    synchronized(job) {
        def property = job.getProperty(ParametersDefinitionProperty)
        def oldImage = property?.getParameterDefinition('IMAGE_TAG')
        def oldAction = property?.getParameterDefinition('ACTION')
        if (!(oldImage instanceof ChoiceParameterDefinition) || oldImage.choices != choices || oldAction == null) {
            def definitions = property?.parameterDefinitions?.findAll { !(it.name in ['ACTION', 'IMAGE_TAG']) } ?: []
            definitions.add(0, new ChoiceParameterDefinition('ACTION', ['DEPLOY', 'ROLLBACK'] as String[], 'DEPLOY: build new or deploy selected image. ROLLBACK: select an existing image.'))
            definitions.add(1, new ChoiceParameterDefinition('IMAGE_TAG', choices as String[], 'BUILD_NEW builds a new immutable tag. Other choices deploy existing images. Tags refresh every 30 seconds in natural ascending order.'))
            while (job.getProperty(ParametersDefinitionProperty) != null) { job.removeProperty(ParametersDefinitionProperty) }
            job.addProperty(new ParametersDefinitionProperty(definitions))
            job.save()
        }
    }
    return choices
}
// Clear the old Declarative parameter ownership, so the new Jenkinsfile preserves UI parameters.
job.getActions().findAll { it.class.name.endsWith('DeclarativeJobPropertyTrackerAction') }.each { job.removeAction(it) }
while (job.getProperty(ParametersDefinitionProperty) != null) { job.removeProperty(ParametersDefinitionProperty) }
job.save()
updateChoices(['ee4865b07b82-4', 'v0.2.0-dev'])
def task = [run: {
    try {
        def node = j.getNode('db01-builder')
        if (node?.toComputer()?.online) {
            def output = new ByteArrayOutputStream()
            def status = node.createLauncher(TaskListener.NULL).launch()
                .cmds('docker', 'image', 'ls', 'kube-ops-ai', '--format', '{{.Tag}}')
                .stdout(output).stderr(output).join()
            if (status != 0) { throw new IOException('Docker tag query failed') }
            def choices = updateChoices(output.toString('UTF-8').readLines())
            new File(j.rootDir, 'image-parameter-status.json').text = JsonOutput.toJson([updatedAt: new Date().toString(), choices: choices])
        }
    } catch (Exception failure) {
        println('IMAGE_PARAMETER_REFRESH_FAILED ' + failure.class.simpleName + ': ' + failure.message)
    }
}] as Runnable
Timer.get().scheduleWithFixedDelay(task, 10L, 30L, TimeUnit.SECONDS)
println('IMAGE_PARAMETER_REFRESH_CONFIGURED')
