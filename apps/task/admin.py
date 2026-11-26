from django.contrib import admin
from django.contrib.admin import ModelAdmin
from task.models import Label, Task, Workflow, WorkflowStatus, WorkflowTransition


# Register your models here.


@admin.register(Task)
class TaskAdmin(ModelAdmin):
    list_display = ('id', 'title','project', 'assignee', 'reporter', 'deadline', 'status')
    list_display_links = ('id', 'title', 'assignee', 'reporter')


@admin.register(Label)
class LabelAdmin(ModelAdmin):
    list_display = ('id', 'name', 'color')
    list_display_links = ('id', 'name', 'color')

@admin.register(Workflow)
class Workflow(ModelAdmin):
    list_display = ('id','name','project')
    list_display_links = ('id','name')


@admin.register(WorkflowStatus)
class WorkflowStatus(ModelAdmin):
    list_display = ('id','workflow','name','category','is_initial')
    list_display_links = ('id','name')

@admin.register(WorkflowTransition)
class WorkflowTransition(ModelAdmin):
    list_display = ('id','workflow','from_status','to_status')
    list_display_links = ('id','workflow')
