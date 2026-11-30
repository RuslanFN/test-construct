<script setup lang="ts">
import { Question } from './schemas';

const props = defineProps<{
    question: Question;
    hint: string;
}>();
</script>
<style lang="css" src="./style.css" />
<template>
    <div class="question">
        <div class="question-text-container">
            <label for="question-text"> Введите текст вопроса:</label>
            <textarea id="question-text" name="question-text" rows="3" class="question-textarea" v-model="props.question.text"></textarea>
        </div>
        <p class="field-hint">{{ props.hint }}</p>
    </div>
</template>
